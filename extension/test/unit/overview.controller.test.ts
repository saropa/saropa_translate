/*
 * Audit > Overview's controller (src/screens/tabs/overview.ts): the state it builds from the check
 * fixtures, the primary action's order, which menu items and suggestion cards apply, and what each
 * click runs. Every run goes to a fake ctx.run, so no process starts, no model runs and nothing is
 * written (repo rules: test with fakes; never the owner go-ahead outside a confirm click).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, OverviewHistory, PrereqData, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { GEAR_OPTIONS, TabId } from "../../src/screens/protocol";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { CONTROLS, OverviewState, createOverview, menuFor, notePlace, overviewState, primaryOf, sortRows } from "../../src/screens/tabs/overview";
import { inventoryEntry } from "../../src/inventory";
import { FIXTURE_ENV, loadFixtures } from "../../src/screens/fixtures";
import { Scheduler } from "../../src/checks/scheduler";
import { RunService } from "../../src/screens/runService";
import { ScreenHost } from "../../src/screens/screenPanel";
import { ServiceRouter } from "../../src/screens/services";
import { TabController } from "../../src/screens/tab";
import { causeText } from "../../src/causes";
import { FIXTURES, t } from "./helpers";

const FOLDER = "D:\\src\\my_app";
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** One fixture file of contract C-D. */
function fixture<T = unknown>(name: string): T {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8")) as T;
}

/** A passed check result made at a fixed time. */
function passed<T>(kind: CheckKind, data: T, at = "2026-11-29T14:03:11Z"): CheckResult<T> {
  return { kind, at, ok: true, data, lastGood: null };
}

/** The usual set of results: prerequisite, project check, history with bad translations, settings, review. */
function results(project = "project-check.ok.json"): Partial<Record<CheckKind, CheckResult>> {
  const history: OverviewHistory = { name: "my_app", progress: fixture("progress-view.ok.json") as OverviewHistory["progress"],
    bad: fixture("bad-translations.ok.json") };
  return {
    prereq: passed("prereq", PRE),
    project: passed("project", fixture<ProjectCheck>(project)),
    history: passed("history", history),
    projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.ok.json"), save_preview: null }),
    review: passed("review", fixture("redo-attention.ok.json")),
  };
}

/** What a fake context recorded. */
interface Rec {
  runs: Omit<RunRequest, "tab" | "click">[];
  confirms: ConfirmRequest[];
  opened: { tab: TabId; focus: unknown }[];
  requested: CheckKind[];
  refreshes: number;
  temps: { name: string; text: string }[];
  /** The data behind each one-click token handed out, by key. */
  oneClicks?: Record<string, unknown>;
}

/** A fake tab context over check results; runs answer from `outcomes` in order, else succeed. */
function fakeCtx(checks: Partial<Record<CheckKind, CheckResult>>, opts: {
  dev?: boolean; translation?: boolean; options?: Record<string, boolean>; outcomes?: Partial<RunOutcome>[];
  memory?: Record<string, unknown>; rec?: Rec; clicked?: boolean; confirmData?: unknown; picked?: string | null;
} = {}): { ctx: TabContext; rec: Rec } {
  const rec: Rec = opts.rec || { runs: [], confirms: [], opened: [], requested: [], refreshes: 0, temps: [] };
  const outcomes = opts.outcomes || [];
  const options = { ...GEAR_OPTIONS, ...(opts.options || {}) };
  const ctx: TabContext = {
    t, tab: "translate", project: { name: "my_app", folder: FOLDER }, dev: !!opts.dev, translation: opts.translation ?? true,
    option: (key) => !!options[key],
    check: <T>(kind: CheckKind) => (checks[kind] as CheckResult<T>) || null,
    requestCheck: (kind) => { rec.requested.push(kind); },
    run: async (request) => {
      rec.runs.push(request);
      const next = outcomes.shift() || {};
      return { ok: true, code: 0, reason: "exit", json: null, log: "L.log", summary: "Finished.", ...next } as RunOutcome;
    },
    askConfirm: (request) => { rec.confirms.push(request); return "c" + rec.confirms.length; },
    confirmData: () => (opts.clicked ? opts.confirmData : null),
    // One-click tokens: the newest data per key is kept, so a test can "click" it with clickOneClick.
    oneClick: (key, data) => { rec.oneClicks = { ...(rec.oneClicks || {}), [key]: data }; return "tok:" + key; },
    clicked: !!opts.clicked,
    ref: (file) => "ref:" + file,
    refresh: () => { rec.refreshes += 1; },
    memory: opts.memory || {},
    open: (tab, focus) => { rec.opened.push({ tab, focus }); },
    focus: () => null,
    pickFile: async () => (opts.picked === undefined ? null : opts.picked),
  };
  return { ctx, rec };
}

/** The state of the tab for some results. */
function stateOf(checks: Partial<Record<CheckKind, CheckResult>>, opts: Parameters<typeof fakeCtx>[1] = {}): OverviewState {
  return overviewState(fakeCtx(checks, opts).ctx);
}

/** A controller whose temp files are recorded, not written. */
function controllerWith(rec: Rec) {
  return createOverview({ writeTemp: (name, text) => { rec.temps.push({ name, text }); return "TMP\\" + name; } });
}

/** Click the confirm bar of the last question: a second context with the click and its data. */
async function clickConfirm(checks: Partial<Record<CheckKind, CheckResult>>, rec: Rec, memory: Record<string, unknown>,
                            opts: Parameters<typeof fakeCtx>[1] = {}): Promise<void> {
  const last = rec.confirms[rec.confirms.length - 1];
  const { ctx } = fakeCtx(checks, { ...opts, rec, memory, clicked: true, confirmData: last.data });
  await controllerWith(rec).confirm!("c", ctx);
}

describe("overview language row: reasons and repair", () => {
  /** The usual results with German's reasons added, as a current tool sends them. */
  function withReasons(): Partial<Record<CheckKind, CheckResult>> {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    check.languages.find((l) => l.locale === "de")!.reasons = [{ severity: "broken", kind: "garbage", count: 1 }];
    return { ...results(), project: passed("project", check) };
  }

  it("opens Problems on a cause the row has, and drops a kind it does not have", async () => {
    const { ctx, rec } = fakeCtx(withReasons());
    await controllerWith(rec).handle("showProblems", { locale: "de", severity: "broken", kind: "garbage" }, ctx);
    await controllerWith(rec).handle("showProblems", { locale: "de", severity: "broken", kind: "made_up" }, ctx);
    // A language row's "N left" opens all of them, not every row of the language.
    await controllerWith(rec).handle("showProblems", { locale: "de", next: "left" }, ctx);
    assert.deepEqual(rec.opened.map((o) => o.focus), [{ locale: "de", severity: "broken", kind: "garbage" },
      { locale: "de", severity: "broken" }, { locale: "de", next: "left" }]);
  });

  it("previews the safe fixes for one language from the row's Repair button", async () => {
    const { ctx, rec } = fakeCtx(withReasons());
    await controllerWith(rec).handle("repairLanguage", { locale: "de" }, ctx);
    assert.equal(rec.runs.length, 1);
    assert.deepEqual(rec.runs[0].args.slice(-2), ["--locale", "de"]);
    assert.ok(rec.runs[0].args.includes("--preview"), "nothing is written before the confirm");
  });

  // UI guide 7.11: nothing can turn translation runs on, so missing texts alone are no warning.
  it("makes a row with only missing texts neutral when translation runs are off", () => {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    Object.assign(check.languages.find((l) => l.locale === "de")!, { broken: 0, warnings: 0, missing: 4 });
    const checks = { ...results(), project: passed("project", check) };
    const level = (translation: boolean) => stateOf(checks, { translation }).languages.find((l) => l.locale === "de")!.level;
    assert.deepEqual([level(false), level(true)], ["neutral", "attention"]);
  });

  // Review fix: the running state comes from the run service's live runs (TabContext.writing), so a run from
  // the Translate tab or a resumed run shows, and only runs that write translation files count.
  it("marks the languages the live runs write as running, from any screen", () => {
    const checks = withReasons();
    const running = (writing: { all: boolean; locales: string[] } | null) => {
      const { ctx } = fakeCtx(checks);
      if (writing) {
        ctx.writing = () => writing;
      }
      return overviewState(ctx).languages.filter((l) => l.running).map((l) => l.locale);
    };
    assert.deepEqual(running(null), [], "no run service: no run");
    assert.deepEqual(running({ all: false, locales: ["de"] }), ["de"]);
    assert.equal(running({ all: true, locales: [] }).length, overviewState(fakeCtx(checks).ctx).languages.length,
      "a run without --locale writes every language");
  });

  it("an action that writes no translation file (Export) does not mark its row as running", async () => {
    const memory: Record<string, unknown> = {};
    const rec: Rec = { runs: [], confirms: [], opened: [], requested: [], refreshes: 0, temps: [] };
    const during: boolean[] = [];
    const { ctx } = fakeCtx(withReasons(), { rec, memory });
    // The run service knows of no write while the export runs; the row's own busy mark is not "running".
    ctx.writing = () => ({ all: false, locales: [] });
    ctx.run = async () => {
      during.push(overviewState(ctx).languages.find((l) => l.locale === "de")!.running);
      return { ok: true, code: 0, reason: "exit", json: null, log: "L.log", summary: "" } as RunOutcome;
    };
    await controllerWith(rec).handle("menu", { locale: "de", item: "export" }, ctx);
    assert.deepEqual(during, [false]);
  });

  it("the safe-fix write names its languages for the running state", async () => {
    const memory: Record<string, unknown> = {};
    const rec: Rec = { runs: [], confirms: [], opened: [], requested: [], refreshes: 0, temps: [] };
    const { ctx } = fakeCtx(withReasons(), { rec, memory, clicked: true,
      confirmData: { kind: "repair", target: "lang:de", ids: ["p1"], locales: ["de"], then: null } });
    await controllerWith(rec).confirm!("c", ctx);
    const write = rec.runs.find((r) => r.args.includes("--apply"))!;
    assert.deepEqual(write.writesLocales, ["de"]);
  });
});

describe("overview state from the checks", () => {
  it("shows skeleton rows before the first result, and the not-available card when Python is missing", () => {
    assert.equal(stateOf({}).view, "first_check");
    assert.equal(stateOf({ prereq: passed("prereq", PRE) }).view, "first_check");
    const noPython = stateOf({ prereq: passed("prereq", { ...PRE, state: "no_python" as const }) });
    assert.equal(noPython.view, "unavailable");
    assert.equal(noPython.prereq?.state, "no_python");
    assert.equal(stateOf({ prereq: passed("prereq", { ...PRE, state: "no_folder" as const }), project: results().project }).view,
      "unavailable", "a missing prerequisite wins over an older result");
  });

  it("names no files, only English, and a failure with the last good result kept", () => {
    assert.equal(stateOf({ ...results("project-check.no-files.json") }).view, "no_files");
    const english = stateOf({ ...results("project-check.only-english.json") });
    assert.equal(english.view, "only_english");
    assert.equal(english.totals?.texts, 1380);
    // A recheck that failed after a good one: the failure line and the last good data, with its time.
    const good = results().project!;
    const failed = stateOf({ ...results(), project: { kind: "project", at: "2026-11-30T10:00:00Z", ok: false, data: null,
      lastGood: { at: good.at, data: good.data }, error: { line: "A translation file cannot be read.", log: "R\\x.log" } } });
    assert.equal(failed.view, "failed");
    assert.equal(failed.error?.line, "A translation file cannot be read.");
    assert.equal(failed.error?.logRef, "ref:R\\x.log");
    assert.equal(failed.checkedAt, good.at);
    assert.equal(failed.languages.length, 8);
    // A failure with nothing good before it is the failed card alone.
    const alone = stateOf({ prereq: passed("prereq", PRE), project: { kind: "project", at: "x", ok: false, data: null, lastGood: null,
      error: { line: "boom" } } });
    assert.equal(alone.view, "failed");
    assert.equal(alone.languages.length, 0);
  });

  it("builds the headline, change note, languages, cards and history from a result", () => {
    const s = stateOf(results());
    assert.equal(s.view, "result");
    assert.equal(s.level, "problem");
    assert.deepEqual(s.primary, { kind: "fix_broken", count: 9 });
    assert.deepEqual(s.change, { at: "2026-11-28T09:12:40Z", items: [{ locale: "de", name: "German", problems: 2, missing: -4 }] });
    assert.deepEqual(s.languages.map((l) => l.locale), ["zh", "fr", "de", "it", "ja", "ko", "pt-BR", "es"], "A to Z by name");
    const de = s.languages.find((l) => l.locale === "de")!;
    assert.equal(de.level, "problem");
    assert.equal(de.review, 2);
    assert.equal(de.bad, 1);
    assert.deepEqual(de.menu, ["translate_missing", "repair", "retranslate_broken", "cleanup_bad", "review_waiting",
      "show_problems", "export_open", "export", "remove_language"]);
    assert.deepEqual(s.cards.map((c) => c.id), ["finish", "repairs", "cleanup"]);
    assert.equal(s.cards[0].total, 48, "every language misses 6 of 1,380 texts: almost finished");
    assert.deepEqual(s.cards[1].languages.map((l) => [l.locale, l.count]), [["de", 7], ["fr", 1], ["ja", 1]]);
    assert.equal(s.cards[2].total, 2);
    assert.equal(s.history?.name, "my_app");
    assert.equal(s.notes?.length, 2);
    assert.equal(s.notes?.[0].level, "problem", "a high-severity settings note is red");
    assert.equal(s.config?.available.some((a) => a.locale === "de"), false, "listed languages cannot be added again");
  });

  it("hides the settings notes when the gear option is off, and counts warnings as problems when asked", () => {
    assert.equal(stateOf(results(), { options: { "audit.includeSettingsCheck": false } }).notes, null);
    const clean = { ...results("project-check.clean.json") };
    assert.equal(stateOf(clean).level, "ok");
  });

  it("shows the settings notes with no files, only English and a failure (the settings check runs in every state)", () => {
    const note = { rule_id: "resx.default_empty_value", severity: "low", detail: "Empty values", evidence: "Site/Pages.resx" };
    const red = { rule_id: "settings.check_failed", severity: "high", detail: "A check stopped", evidence: "x.rule" };
    // No translation files (a .resx project): the notes come with the no-files card.
    const noFiles = { ...fixture<ProjectCheck>("project-check.no-files.json"), settings_notes: [note] };
    const s1 = stateOf({ ...results(), project: passed("project", noFiles) });
    assert.equal(s1.view, "no_files");
    // The kind, its title and its fix travel with the note (an older tool sends no fix: empty, the screen words one).
    assert.deepEqual(s1.notes, [{ level: "attention", detail: "Empty values", evidence: "Site/Pages.resx",
      ruleId: "resx.default_empty_value", title: "resx.default_empty_value", fix: "", ref: null, gone: false }]);
    // Only English: the same.
    const english = { ...fixture<ProjectCheck>("project-check.only-english.json"), settings_notes: [red] };
    const s2 = stateOf({ ...results(), project: passed("project", english) });
    assert.equal(s2.view, "only_english");
    assert.equal(s2.notes?.[0].level, "problem", "a settings check that stopped is red");
    // A failure with nothing good before it: the failed run's own notes beside its error line.
    const failedDoc = { ...fixture<ProjectCheck>("project-check.failed.json"), settings_notes: [note] };
    const alone = stateOf({ prereq: passed("prereq", PRE), project: { kind: "project", at: "x", ok: false, data: null,
      lastGood: null, error: { line: "A translation file cannot be read." }, partial: failedDoc } });
    assert.equal(alone.view, "failed");
    assert.equal(alone.error?.line, "A translation file cannot be read.");
    assert.equal(alone.notes?.length, 1);
    // A failure after a good result: the failed run's notes are newer, so they replace the old ones.
    const good = results().project!;
    const after = stateOf({ ...results(), project: { kind: "project", at: "y", ok: false, data: null,
      lastGood: { at: good.at, data: good.data }, error: { line: "boom" }, partial: failedDoc } });
    assert.deepEqual(after.notes?.map((n) => n.evidence), ["Site/Pages.resx"]);
    // The gear option still hides them in every view.
    assert.equal(stateOf({ ...results(), project: passed("project", noFiles) },
      { options: { "audit.includeSettingsCheck": false } }).notes, null);
  });

  it("gives each settings note a link at the tool's file and line, says when the file is gone, and keeps old notes as text", () => {
    // Findings surfacing item 4: the evidence opens at its line; only the tool's file and line are read.
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ov-notes-"));
    try {
      fs.mkdirSync(path.join(dir, "scripts"));
      fs.writeFileSync(path.join(dir, "scripts", "engine.py"), "a\nb\n");
      const refs: { file: string; line?: number }[] = [];
      const { ctx } = fakeCtx({});
      const local = { ...ctx, project: { name: "p", folder: dir }, ref: (file: string, line?: number) => { refs.push({ file, line }); return "ref:" + refs.length; } };
      // A file with a line: a token for that file at that line.
      assert.deepEqual(notePlace({ file: "scripts/engine.py", line: 2 }, local), { ref: "ref:1", gone: false });
      assert.deepEqual(refs[0], { file: path.join(dir, "scripts", "engine.py"), line: 2 });
      // A bare path (null line) opens the file at the top.
      assert.deepEqual(notePlace({ file: "scripts/engine.py", line: null }, local), { ref: "ref:2", gone: false });
      assert.equal(refs[1].line, undefined);
      // A file removed since the check: no dead link, the card says it is gone.
      assert.deepEqual(notePlace({ file: "scripts/old.py", line: 4 }, local), { ref: null, gone: true });
      // A folder cannot open in an editor: plain text, not gone.
      assert.deepEqual(notePlace({ file: "scripts", line: null }, local), { ref: null, gone: false });
      // An older document (no file field) and a failed-check note (null file): plain text, no second parser.
      assert.deepEqual(notePlace({}, local), { ref: null, gone: false });
      assert.deepEqual(notePlace({ file: null, line: null }, local), { ref: null, gone: false });
      assert.equal(refs.length, 2, "no token for a note that opens nothing");
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it("flags the tool's own folder (hub_repo) beside null notes, and only when the settings part is on", () => {
    const hub = { ...fixture<ProjectCheck>("project-check.ok.json"), settings_notes: null, hub_repo: true };
    const s = stateOf({ ...results(), project: passed("project", hub) });
    assert.equal(s.notes, null);
    assert.equal(s.hubRepo, true);
    // The gear option off hides the whole settings part, the explanation too.
    assert.equal(stateOf({ ...results(), project: passed("project", hub) }, { options: { "audit.includeSettingsCheck": false } }).hubRepo, false);
    // A normal project, and null notes without the field, never claim the hub case.
    assert.equal(stateOf(results()).hubRepo, false);
    assert.equal(stateOf({ ...results(), project: passed("project", { ...hub, hub_repo: undefined }) }).hubRepo, false);
  });

  it("chooses the primary action in order: broken, missing, then the commit check; never review", () => {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    assert.equal(primaryOf(check)?.kind, "fix_broken");
    assert.equal(primaryOf({ ...check, totals: { ...check.totals, broken: 0 } })?.kind, "translate_missing");
    assert.equal(primaryOf({ ...check, totals: { ...check.totals, broken: 0, missing: 0, warnings: 0 } })?.kind, "commit_check");
    // Warnings only: the yellow headline opens the warnings, not the commit check (UI guide 7.11).
    assert.deepEqual(primaryOf({ ...check, totals: { ...check.totals, broken: 0, missing: 0, warnings: 4 } }), { kind: "show_warnings", count: 4 });
    assert.equal(primaryOf({ ...check, totals: { ...check.totals, broken: 0, missing: 0, warnings: 0 } })?.kind, "commit_check");
    // All clean: no suggestion cards, the commit check offered.
    const clean = stateOf({ ...results("project-check.clean.json"), history: passed("history", { name: "my_app", progress: null, bad: null }) });
    assert.deepEqual(clean.cards, []);
    assert.equal(clean.primary?.kind, "commit_check", "texts listed in Review ask for nothing");
  });

  it("shows only the menu items that apply", () => {
    const base = { total: 10, warnings: 0, broken: 0, missing: 0, review: 0, bad: 0, listed: "both" as const };
    assert.deepEqual(menuFor(base, true), ["export", "remove_language"]);
    assert.deepEqual(menuFor({ ...base, listed: "disk_only" }, false), ["export", "add_to_list"]);
    assert.deepEqual(menuFor({ ...base, missing: 2 }, true), ["translate_missing", "show_problems", "export_open", "export", "remove_language"]);
    assert.deepEqual(menuFor({ ...base, total: 0 }, false), []);
  });

  it("marks model items off with a reason when translation runs are off", () => {
    const s = stateOf(results(), { translation: false });
    const de = s.languages.find((l) => l.locale === "de")!;
    assert.equal(de.off.translate_missing, "translation_off");
    assert.equal(de.off.repair, undefined, "safe fixes need no model");
    assert.equal(s.cards.find((c) => c.id === "finish")?.off, "translation_off");
    assert.equal(s.cards.find((c) => c.id === "cleanup")?.off, null);
  });

  it("sorts by name or by completeness with the least complete first", () => {
    const s = stateOf(results());
    assert.deepEqual(sortRows(s.languages, "complete").map((l) => l.locale).slice(0, 2), ["de", "fr"]);
    assert.deepEqual(sortRows(s.languages, "name").map((l) => l.name).slice(0, 2), ["Chinese", "French"]);
  });

  it("marks languages found on disk but not listed, with only Add to Project Languages", () => {
    const checks = results();
    checks.projconf = passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"), save_preview:
      { diff: [{ field: "locales", before: ["de"], after: ["de", "ko-KR"] }], refused: [] } });
    const s = stateOf(checks);
    const ar = s.languages.find((l) => l.locale === "ar")!;
    assert.equal(ar.listed, "disk_only");
    assert.deepEqual(ar.menu, ["add_to_list"]);
    assert.deepEqual(s.config?.candidates.map((c) => c.likely), [true, false]);
    // The bar names the change, not only its count (owner report: "1 change" with nothing said).
    assert.deepEqual(s.config?.save, { changes: 1, fields: ["locales"], refused: [],
      items: [{ field: "locales", added: ["Korean (South Korea)"], removed: [] }] });
  });
});

describe("overview actions", () => {
  it("every control names an inventory row", () => {
    for (const c of CONTROLS) {
      assert.ok(inventoryEntry(c.fn), c.fn);
    }
  });

  it("the primary button opens the tab where the work is done, with the filter it names", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controllerWith(rec).handle("primary", null, ctx);
    assert.deepEqual(rec.opened, [{ tab: "problems", focus: { severity: "broken" } }]);
    assert.equal(rec.runs.length, 0, "a link runs nothing");
  });

  it("the Only English card counts uncertain texts apart and opens Problems on the unused texts", async () => {
    // Why: English-only projects now get the unused scan; the card names both counts and links to the rows.
    const base = fixture<ProjectCheck>("project-check.only-english.json");
    const english = { ...base, totals: { ...base.totals, unused: 2 }, unused: [
      { key: "a", resource: "lib/l10n/app_en.arb", dynamic: false },
      { key: "b", resource: "lib/l10n/app_en.arb", dynamic: false },
      { key: "c", resource: "lib/l10n/app_en.arb", dynamic: true, reason: "dynamic_prefix" }] };
    const checks = { ...results(), project: passed("project", english) };
    const s = stateOf(checks);
    assert.equal(s.view, "only_english");
    assert.equal(s.totals?.unused, 2);
    assert.equal(s.uncertain, 1);
    const { ctx, rec } = fakeCtx(checks);
    await controllerWith(rec).handle("showProblems", { severity: "unused" }, ctx);
    assert.deepEqual(rec.opened, [{ tab: "problems", focus: { severity: "unused" } }]);
    assert.equal(rec.runs.length, 0, "a link runs nothing");
  });

  it("a language row's button opens exactly that language's texts of that severity", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controllerWith(rec).handle("showProblems", { locale: "de", severity: "broken" }, ctx);
    assert.deepEqual(rec.opened, [{ tab: "problems", focus: { locale: "de", severity: "broken" } }]);
  });

  it("the status filter is remembered; an unknown one shows every row", async () => {
    const { ctx, rec } = fakeCtx(results());
    const c = controllerWith(rec);
    assert.equal((c.state(ctx) as OverviewState).filter, "all");
    for (const by of ["problem", "untranslated"] as const) {
      await c.handle("statusFilter", { by }, ctx);
      assert.equal((c.state(ctx) as OverviewState).filter, by);
    }
    await c.handle("statusFilter", { by: "nonsense" }, ctx);
    assert.equal((c.state(ctx) as OverviewState).filter, "all");
  });

  it("sort is remembered; unknown ops and stale menu choices only redraw", async () => {
    const { ctx, rec } = fakeCtx(results());
    const c = controllerWith(rec);
    await c.handle("sort", { by: "complete" }, ctx);
    assert.equal((c.state(ctx) as OverviewState).sort, "complete");
    await c.handle("sort", { by: "nonsense" }, ctx);
    assert.equal((c.state(ctx) as OverviewState).sort, "name");
    await c.handle("menu", { locale: "es", item: "repair" }, ctx);
    await c.handle("menu", { locale: "xx", item: "export" }, ctx);
    await c.handle("nope", null, ctx);
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    assert.ok(rec.refreshes >= 3);
  });

  // Owner screenshot: a row's run said "Ollama is not running" twice (run bar and result line) and sent the person
  // to Setup > Engine. The result line is now the one place it is said, and it clears itself once Ollama answers.
  it("a row blocked by a stopped Ollama says it once, and offers Run Again once Ollama answers", async () => {
    const checks: Partial<Record<CheckKind, CheckResult>> = { ...results(),
      engines: passed("engines", { ollama: { installed: true, running: false } }, "2026-12-03T10:00:00Z") };
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    await controllerWith(rec).handle("menu", { locale: "de", item: "retranslate_broken" }, ctx);
    await clickConfirm(checks, rec, memory, { outcomes: [{ ok: false, code: 1, summary: "Ollama is not running. Start Ollama. Then try again.",
      endedAt: "2026-12-03T10:01:00Z", cause: { code: "ollama_not_running", line: "Ollama is not running.", fix: "Start Ollama. Then try again." } }] });
    // The run bar steps aside when the run ends; the frame puts the cause's Start Ollama beside the line.
    assert.equal(rec.runs[0].resultInTab, true);
    const blocked = overviewState(fakeCtx(checks, { memory }).ctx).languages.find((l) => l.locale === "de")!;
    assert.equal(blocked.result?.level, "problem");
    const line = () => overviewState(fakeCtx(checks, { memory }).ctx).languages.find((l) => l.locale === "de")!.result!;
    // A check that began before the run failed proves nothing, even when it finished after: the line stays blocked.
    checks.engines = { ...passed("engines", { ollama: { installed: true, running: true } }, "2026-12-03T10:01:30Z"),
      startedAt: "2026-12-03T10:00:50Z" };
    assert.equal(line().level, "problem");
    // A check begun after the failure says Ollama runs (after Start Ollama): the line says so and asks to run again.
    checks.engines = passed("engines", { ollama: { installed: true, running: true } }, "2026-12-03T10:05:00Z");
    assert.equal(line().level, "attention");
    assert.match(line().line, /Ollama is running now/);
  });

  // Review fix: the button belongs to the row's own line, so an older blocked row keeps it after other runs.
  it("every row blocked by a stopped Ollama keeps its own Start Ollama; a newer line is not turned with it", async () => {
    const checks: Partial<Record<CheckKind, CheckResult>> = { ...results(),
      engines: passed("engines", { ollama: { installed: true, running: false } }, "2026-12-03T10:00:00Z") };
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    const down = { ok: false, code: 1, summary: "Ollama is not running. Start Ollama. Then try again.", endedAt: "2026-12-03T10:01:00Z",
      cause: { code: "ollama_not_running", line: "Ollama is not running.", fix: "Start Ollama. Then try again.",
        action: { label: "Start Ollama", op: "startOllama" } } };
    // Retranslate is offered only where texts are wrong: German, French and Japanese in the fixture.
    for (const locale of ["de", "fr"]) {
      await controllerWith(rec).handle("menu", { locale, item: "retranslate_broken" }, ctx);
      await clickConfirm(checks, rec, memory, { outcomes: [down] });
    }
    // The line draws the button itself, so the frame must not add a second one.
    assert.equal(rec.runs[0].ownFix, true);
    const row = (locale: string) => overviewState(fakeCtx(checks, { memory }).ctx).languages.find((l) => l.locale === locale)!;
    // The tokens are the fake context's one-use page tokens, not keys.
    assert.deepEqual(row("de").result?.action, { label: "Start Ollama", token: "tok:startOllama:lang:de" }); // secret-guard: allow
    assert.deepEqual(row("fr").result?.action, { label: "Start Ollama", token: "tok:startOllama:lang:fr" }); // secret-guard: allow
    // A later, unrelated line for German replaces the blocked one and survives Ollama coming up.
    (memory.results as Record<string, unknown>)["lang:de"] = { level: "ok", line: "Report saved." };
    checks.engines = passed("engines", { ollama: { installed: true, running: true } }, "2026-12-03T10:05:00Z");
    assert.equal(row("de").result?.line, "Report saved.");
    assert.match(row("fr").result!.line, /Ollama is running now/);
  });

  // Review fix: a run that ended well but wrote nothing showed the green "translated and checked" line.
  it("a run whose texts were all held back says so, with Open Review, never the done sentence", async () => {
    const checks = results();
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    await controllerWith(rec).handle("menu", { locale: "de", item: "retranslate_broken" }, ctx);
    await clickConfirm(checks, rec, memory, { outcomes: [{ summary: "Every new text was held back by checks. Review them under Run > Review.",
      cause: { code: "all_held", line: "Every new text was held back by checks.", fix: "Review them under Run > Review.",
        action: { label: "Open Review", tab: "review" } } }] });
    const result = overviewState(fakeCtx(checks, { memory }).ctx).languages.find((l) => l.locale === "de")!.result!;
    assert.equal(result.level, "attention");
    assert.match(result.line, /held back/);
    assert.deepEqual(result.action, { label: "Open Review", tab: "review" });
  });

  // UI plan 4.6: plain translating of missing texts hands over to Translate with that one language as the
  // run's scope; nothing is asked or run on Overview, so the go-ahead rule is Translate's alone.
  it("translate missing hands over to Translate with the language, asking and running nothing here", async () => {
    const checks = results();
    const { ctx, rec } = fakeCtx(checks);
    const c = controllerWith(rec);
    await c.handle("menu", { locale: "de", item: "translate_missing" }, ctx);
    await c.handle("translateLanguage", { locale: "de" }, ctx);
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    assert.deepEqual(rec.opened, [{ tab: "translate", focus: { locale: "de" } }, { tab: "translate", focus: { locale: "de" } }]);
    // A stale click (no such language, or nothing missing) opens nothing and says so in the row's card.
    const memory = ctx.memory as { results?: Record<string, { line: string }> };
    await c.handle("translateLanguage", { locale: "xx" }, ctx);
    assert.equal(rec.opened.length, 2);
    assert.equal(memory.results!["lang:xx"].line, "Already translated. The list is updated.");
    await c.handle("repairLanguage", { locale: "xx" }, ctx);
    assert.equal(memory.results!["lang:xx"].line, "Already repaired. The list is updated.");
    // The Few texts left card hands over too: one language with it, several open Translate as it is.
    await c.handle("card", { id: "finish" }, ctx);
    assert.equal(rec.opened.at(-1)!.tab, "translate");
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    // The language list lives on Setup > Languages; the headline link and the row menu open it.
    await c.handle("openLanguages", null, ctx);
    assert.deepEqual(rec.opened.at(-1), { tab: "languages", focus: { section: "languages" } });
  });

  // Item 28 (Overview part): repair --apply is refused by the host in an outdated window, so Overview's
  // Repair says why at once instead of previewing a write that cannot happen.
  it("an outdated window refuses Repair beside the row and the card, with the reason and its fix", async () => {
    const checks = results();
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    const old = { ...ctx, outdated: () => ({ running: "0.4.1", installed: "0.4.2" }) } as unknown as TabContext;
    assert.deepEqual(overviewState(old).outdated, { text: "This window runs Saropa Translate 0.4.1; 0.4.2 is installed." });
    assert.equal(overviewState(ctx).outdated, null);
    const c = controllerWith(rec);
    await c.handle("repairLanguage", { locale: "de" }, old);
    await c.handle("menu", { locale: "de", item: "repair" }, old);
    await c.handle("card", { id: "repairs" }, old);
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    const s = overviewState(old);
    assert.match(s.languages.find((l) => l.locale === "de")!.result!.line, /0\.4\.1; 0\.4\.2 is installed\. Use Reload Window/);
    assert.match(s.cards.find((card) => card.id === "repairs")!.result!.line, /Use Reload Window/);
  });

  // Plan 6b and 9.8: safe fixes are written by rules with a backup and offer Undo, so they run on the same click.
  it("safe fixes: a preview first, then on the same click the write of exactly the previewed ids, with Undo", async () => {
    const checks = results();
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: fixture("repair.ok.json") }, { json: fixture("repair-apply.ok.json") }] });
    await controllerWith(rec).handle("menu", { locale: "de", item: "repair" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["repair", "my_app", "--preview", "--json", "--locale", "de"]);
    assert.ok(!rec.runs[0].ownerGo && !rec.runs[0].writesProject, "the preview reads only");
    assert.equal(rec.confirms.length, 0);
    // The third repair of the fixture is a suggestion a person must read first: never written by this click.
    assert.deepEqual(JSON.parse(rec.temps[0].text), ["r-cf02e30e93e799a2", "r-bf357e5635fd9ec9"]);
    assert.equal(rec.runs[1].args[2], "--apply");
    assert.equal(rec.runs[1].args[4], "TMP\\" + rec.temps[0].name);
    assert.equal(rec.runs[1].writesProject, true);
    assert.ok(!rec.runs[1].ownerGo, "safe fixes need no model");
    // The result line carries Undo of the run the backup folder names.
    const line = overviewState(ctx).languages.find((l) => l.locale === "de")!.result!;
    assert.equal(line.undo!.text, "The texts before the fixes are kept as a backup.");
    assert.equal(line.undo!.token, "tok:undo:lang:de");
    assert.equal(controllerWith(rec).anchor!("oneClick", "undo:lang:de", ctx), "lang:de");
    const undo = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!["undo:lang:de"],
      outcomes: [{ json: { schema: "restore.v1", restored: 3, summary: "Restored 3 values." } }] });
    await controllerWith(rec).confirm!("tok:undo:lang:de", undo.ctx);
    assert.deepEqual(rec.runs[2].args, ["restore", "my_app", "--run", "repair-20261129T140311Z-1a2b3c4d", "--apply", "--json"]);
    // Undo writes the fixed language back, so it says so (the automatic commit follows writes).
    assert.deepEqual((rec.runs[2] as { writesLocales?: string[] }).writesLocales, ["de"]);
    assert.equal(overviewState(ctx).languages.find((l) => l.locale === "de")!.result!.undo!.text,
      "Undone: the fixed texts are back as they were before.");
  });

  // Owner report (Repair N Texts, contacts): the card said "cannot be read ... Correct that file" twice (run bar and line)
  // with no fix button. The line is the one place now (the run bar steps aside), with Remove Duplicate Texts on it.
  it("a failed repair preview is said once, on the row, with the cause's fix button", async () => {
    const checks = results();
    const cause = causeText(t, { code: "duplicate_keys", facts: { file: "lib/l10n/app_de.arb", key: "k", locale: "de" } });
    const summary = `${cause.line} ${cause.fix}`;
    const { ctx, rec } = fakeCtx(checks, { outcomes: [{ ok: false, code: 1, json: null, summary, cause }] });
    await controllerWith(rec).handle("menu", { locale: "de", item: "repair" }, ctx);
    assert.equal(rec.runs[0].resultInTab, true, "the run bar does not repeat the line");
    const line = overviewState(ctx).languages.find((l) => l.locale === "de")!.result!;
    assert.equal(line.line, `${summary} Nothing was changed.`);
    // Finish's third step removes the duplicates (status.finish.test.ts), so the line's button leads there.
    assert.equal(line.action?.label, "Finish");
  });

  it("a repair preview that skipped the only language says why with its fix, never 'no safe fixes'", async () => {
    const checks = results();
    const cause = causeText(t, { code: "languages_skipped", facts: { locales: "de", file: "lib/l10n/app_de.arb", reason: "duplicate_keys", locale: "de" } });
    const { ctx, rec } = fakeCtx(checks, { outcomes: [{ json: { schema: "repair.v1", repairs: [], skipped: [],
      unreadable: [{ locale: "de", file: "lib/l10n/app_de.arb", code: "duplicate_keys", detail: "d" }] }, cause }] });
    await controllerWith(rec).handle("menu", { locale: "de", item: "repair" }, ctx);
    assert.equal(rec.runs.length, 1, "nothing is written");
    const line = overviewState(ctx).languages.find((l) => l.locale === "de")!.result!;
    assert.equal(line.level, "problem");
    assert.match(line.line, /^Not translated: de\./);
    assert.equal(line.action?.label, "Finish");
  });

  it("the repairs card fixes first, then retranslates the rest with the engine; a refused fix stops it", async () => {
    const checks = results();
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: fixture("repair.ok.json") }] });
    await controllerWith(rec).handle("card", { id: "repairs" }, ctx);
    assert.deepEqual(rec.runs[0].args.slice(-6), ["--locale", "de", "--locale", "fr", "--locale", "ja"]);
    assert.equal(rec.confirms[0].action, "Fix and Retranslate");
    await clickConfirm(checks, rec, memory, { outcomes: [{ json: fixture("repair-apply.ok.json") }, {}] });
    assert.equal(rec.runs.length, 3);
    assert.deepEqual(rec.runs[2].args, ["run", "my_app", "--level", "failed", "--locale", "de", "--locale", "fr", "--locale", "ja"]);
    assert.equal(rec.runs[2].ownerGo, true);
    // Again, with a refused fix: the model run never starts and the line says why.
    const memory2 = {};
    const second = fakeCtx(checks, { memory: memory2, outcomes: [{ json: fixture("repair.ok.json") }] });
    await controllerWith(second.rec).handle("card", { id: "repairs" }, second.ctx);
    await clickConfirm(checks, second.rec, memory2, { outcomes: [{ ok: false, code: 1, json: fixture("repair-apply.partial.json") }] });
    assert.equal(second.rec.runs.length, 2);
    const card = overviewState(fakeCtx(checks, { memory: memory2 }).ctx).cards.find((c) => c.id === "repairs")!;
    assert.equal(card.result?.level, "problem");
    // One written fix reads in the singular (it used to say "1 safe fixes written").
    assert.equal(card.result?.line, "1 safe fix written, 1 refused: The text changed since the preview.");
    // A partly refused write names its next act.
    assert.equal(card.result?.action?.label, "Open Problems");
    // Adversarial review: Stop during the fixes never goes on to the model run.
    const memory3 = {};
    const third = fakeCtx(checks, { memory: memory3, outcomes: [{ json: fixture("repair.ok.json") }] });
    await controllerWith(third.rec).handle("card", { id: "repairs" }, third.ctx);
    await clickConfirm(checks, third.rec, memory3, { outcomes: [{ ok: false, reason: "cancel", json: fixture("repair-apply.ok.json") }, {}] });
    assert.equal(third.rec.runs.length, 2, "no retranslation after Stop");
  });

  // Run Again after "fix and retranslate" must repeat only the retranslation: the fixes are already written.
  it("a blocked fix-and-retranslate repeats the retranslation alone, behind its own question", async () => {
    const checks = results();
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: fixture("repair.ok.json") }] });
    await controllerWith(rec).handle("card", { id: "repairs" }, ctx);
    const first = rec.confirms[0];
    const click = fakeCtx(checks, { rec, memory, clicked: true, confirmData: first.data,
      outcomes: [{ json: fixture("repair-apply.ok.json") }, { ok: false, code: 1 }] });
    await controllerWith(rec).confirm!("c", click.ctx);
    // The second run of the click declares its own question; the write before it declares none.
    const declared = rec.runs.map((r) => (r as { repeat?: unknown }).repeat).filter((r) => typeof r === "object");
    const repeats = declared as ConfirmRequest[];
    assert.equal(repeats.length, 1);
    assert.equal(repeats[0].action, "Retranslate Wrong Translations");
    assert.match(repeats[0].text, /^Retranslate the wrong translations in German/);
    // Run Again asks it in the same card; its click runs the retranslation only.
    const again = fakeCtx(checks, { rec, memory });
    controllerWith(rec).repeat!(repeats[0], again.ctx, { failedAt: "2026-11-30T14:00:00.000Z" });
    assert.equal(overviewState(again.ctx).confirmFor, "card:repairs");
    const before = rec.runs.length;
    await clickConfirm(checks, rec, memory);
    assert.equal(rec.runs.length, before + 1);
    assert.deepEqual(rec.runs[before].args.slice(0, 4), ["run", "my_app", "--level", "failed"]);
  });

  // Plan 9.8 (undo, not confirm): the purge journals what it removes, so it runs on its click and offers Undo.
  it("cleanup removes the bad saved translations of the whole project on its click and offers Undo", async () => {
    const checks = results();
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: { undo_id: "abc123def456" } }] });
    await controllerWith(rec).handle("card", { id: "cleanup" }, ctx);
    assert.equal(rec.confirms.length, 0, "no question first");
    assert.deepEqual(rec.runs[0].args, ["bad_translations", "--purge", "--project", FOLDER, "--json"]);
    assert.ok(!rec.runs[0].ownerGo);
    assert.ok(!rec.runs[0].writesProject, "only the tool's saved copy changes");
    assert.deepEqual(rec.requested, ["history"]);
    const line = overviewState(ctx).cards.find((c) => c.id === "cleanup")!.result!;
    assert.equal(line.line, "2 bad saved translations were removed in every language.");
    assert.equal(line.undo!.text, "The removed translations are kept, so they can be put back.");
    const undo = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!["undo:card:cleanup"],
      outcomes: [{ ok: false, code: 1, json: { ok: false, restored: 0, kept: 0, refused_reason: "already" } }] });
    await controllerWith(rec).confirm!("tok:undo:card:cleanup", undo.ctx);
    assert.deepEqual(rec.runs[1].args, ["bad_translations", "--undo", "abc123def456", "--project", FOLDER, "--json"]);
    const after = overviewState(ctx).cards.find((c) => c.id === "cleanup")!.result!;
    // Already undone: nothing can clear it, so the line is neutral information without a button (7.11).
    assert.equal(after.undo!.text, "These saved translations were already put back.");
    assert.equal(after.undo!.tone, "neutral");
    assert.equal(after.undo!.token, null);
  });

  it("an off model action says why instead of asking", async () => {
    const { ctx, rec } = fakeCtx(results(), { translation: false });
    await controllerWith(rec).handle("card", { id: "finish" }, ctx);
    assert.equal(rec.confirms.length, 0);
    assert.equal(overviewState(ctx).cards[0].result?.line, "Translation runs are off in this build.");
    // Nothing can turn translation on here, so the line is a neutral fact, not a warning (UI guide 7.11).
    assert.equal(overviewState(ctx).cards[0].result?.level, "neutral");
  });

  it("show problems and review waiting open their tabs with the language", async () => {
    const { ctx, rec } = fakeCtx(results());
    const c = controllerWith(rec);
    await c.handle("menu", { locale: "de", item: "show_problems" }, ctx);
    await c.handle("menu", { locale: "de", item: "review_waiting" }, ctx);
    assert.deepEqual(rec.opened, [{ tab: "problems", focus: { locale: "de" } }, { tab: "review", focus: { locale: "de" } }]);
  });

  it("export writes one language's report into the project's reports folder", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controllerWith(rec).handle("menu", { locale: "fr", item: "export" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["report", "--out", path.join(FOLDER, "reports"), "--projects", "my_app", "--locales", "fr",
      "--format", "html"]);
    assert.equal(rec.runs[0].log, "always");
  });

  // Plan 6b and 9.8: Remove Language changes only the tool's copy, which is backed up, so it runs on its click.
  it("add a language only from the tool's list; remove runs on its click with Undo; both recheck the settings", async () => {
    const checks = results();
    const memory = {};
    const removed = { ...fixture<Record<string, unknown>>("project-config-change.ok.json"), backup_run: "projconf-change-20261204T000000Z-abcd1234" };
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: fixture("project-config-change.ok.json") }, { json: removed }] });
    const c = controllerWith(rec);
    await c.handle("addLanguage", { locale: "zz-not-a-language" }, ctx);
    assert.equal(rec.runs.length, 0, "a language outside the list is refused");
    await c.handle("addLanguage", { locale: "nl" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-locale", "--value", "nl", "--json"]);
    assert.ok(rec.requested.includes("projconf"));
    await c.handle("menu", { locale: "de", item: "remove_language" }, ctx);
    assert.equal(rec.confirms.length, 0, "no question first");
    assert.deepEqual(rec.runs[1].args.slice(3, 7), ["--op", "remove-locale", "--value", "de"]);
    const line = overviewState(ctx).languages.find((l) => l.locale === "de")!.result!;
    assert.equal(line.undo!.text, "The language list before this change is kept as a backup.");
    const undo = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!["undo:lang:de"],
      outcomes: [{ json: { schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "x" } }] });
    await controllerWith(rec).confirm!("tok:undo:lang:de", undo.ctx);
    assert.deepEqual(rec.runs[2].args, ["restore", "my_app", "--run", "projconf-change-20261204T000000Z-abcd1234", "--apply", "--json"]);
    assert.equal(overviewState(ctx).languages.find((l) => l.locale === "de")!.result!.undo!.text, "Undone: German is back in the project's languages.");
  });

  it("a manifest left out of the settings is listed and Add to Settings changes only the tool's copy", async () => {
    // The settings omit package.nls.json; only that reported file may be added (no text box).
    const checks = results();
    const base = (checks.projconf as CheckResult<ProjectConfig>).data!;
    checks.projconf = passed("projconf", { ...base, detected: { ...base.detected,
      unlisted: [{ file: "package.nls.json", adapter: "vscode_nls", locales: [], next: "" }] } });
    const { ctx, rec } = fakeCtx(checks, { outcomes: [{ json: fixture("project-config-change.ok.json") }] });
    assert.deepEqual(overviewState(ctx).config?.unlisted, ["package.nls.json"]);
    const c = controllerWith(rec);
    await c.handle("addResource", { file: "other.json" }, ctx);
    assert.equal(rec.runs.length, 0, "a file the tool did not report is refused");
    await c.handle("addResource", { file: "package.nls.json" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-resource", "--value", "package.nls.json", "--json"]);
    assert.match(overviewState(ctx).result?.line || "", /^package\.nls\.json was added to the settings\./);
  });

  /** Results where the tool reports these manifest files as left out of the settings. */
  function leftOutChecks(files: string[]) {
    const checks = results();
    const base = (checks.projconf as CheckResult<ProjectConfig>).data!;
    checks.projconf = passed("projconf", { ...base, detected: { ...base.detected,
      unlisted: files.map((file) => ({ file, adapter: "vscode_nls", locales: [], next: "" })) } });
    return checks;
  }

  // Plan 6b and 9.8: Add All changes only the tool's copy, in one change that backs it up, so it runs on its click.
  it("Add All adds every reported file in one add-resources change on its click and offers Undo in the notes card", async () => {
    const checks = leftOutChecks(["package.nls.json", "other/package.nls.json"]);
    const memory = {};
    const changed = { ...fixture<Record<string, unknown>>("project-config-change.ok.json"), backup_run: "projconf-change-20261204T000000Z-abcd1234" };
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: changed }] });
    const c = controllerWith(rec);
    assert.equal(c.anchor!("addAllResources", null, ctx), "notes");
    await c.handle("addAllResources", null, ctx);
    assert.equal(rec.confirms.length, 0, "no question first");
    // One change naming both files (one per line), never a project write.
    assert.deepEqual(rec.runs.map((r) => r.args.slice(3, 7)), [["--op", "add-resources", "--value", "package.nls.json\nother/package.nls.json"]]);
    assert.ok(rec.runs.every((r) => !r.writesProject), "only the tool's copy changes; Save to Project writes");
    const result = overviewState(ctx).notesResult!;
    assert.equal(result.level, "ok");
    assert.match(result.line, /^2 files were added to the settings\. Save to the project to keep them/);
    assert.ok(rec.requested.includes("projconf") && rec.requested.includes("project"), "the settings and counts follow");
    assert.equal(result.undo!.text, "The settings before this change are kept as a backup.");
    const undo = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!["undo:notes"],
      outcomes: [{ json: { schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "x" } }] });
    await controllerWith(rec).confirm!("tok:undo:notes", undo.ctx);
    assert.deepEqual(rec.runs[1].args, ["restore", "my_app", "--run", "projconf-change-20261204T000000Z-abcd1234", "--apply", "--json"]);
    assert.equal(overviewState(ctx).notesResult!.undo!.text, "Undone: the files are left out of the settings again.");
  });

  it("Add All keeps the tool's refusal as its line; fewer than two files is a plain line", async () => {
    const checks = leftOutChecks(["a.nls.json", "b.nls.json", "c.nls.json"]);
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ ok: false, code: 1, json: fixture("project-config-change.refused.json") }] });
    await controllerWith(rec).handle("addAllResources", null, ctx);
    // One change for all three: refused as a whole, nothing added and no Undo.
    assert.equal(rec.runs.length, 1);
    const line = overviewState(ctx).notesResult!;
    assert.equal(line.level, "problem");
    assert.equal(line.undo, undefined);
    // One file: the per-file button is the way; the click still ends in a visible line, with no bar and no run.
    const one = leftOutChecks(["a.nls.json"]);
    const solo = fakeCtx(one, { memory: {} });
    await controllerWith(solo.rec).handle("addAllResources", null, solo.ctx);
    assert.equal(solo.rec.confirms.length, 0);
    assert.equal(solo.rec.runs.length, 0);
    const soloLine = overviewState(solo.ctx).notesResult;
    assert.equal(soloLine?.level, "neutral");
    assert.match(soloLine?.line || "", /Use Add to Settings on the file\.$/);
  });

  it("Add All works while changes are not allowed: it never writes the project, the save bar keeps that gate", async () => {
    const checks = leftOutChecks(["a.nls.json", "b.nls.json"]);
    // Not approved, export folder inside the project: Save to Project is blocked, adding to the tool's copy is not.
    checks.review = passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") });
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    assert.equal(overviewState(ctx).approval, "needed");
    await controllerWith(rec).handle("addAllResources", null, ctx);
    assert.equal(rec.runs.length, 1);
    assert.ok(rec.runs.every((r) => !r.writesProject));
  });

  /** A project-config-manifest-text.v1 document as the tool prints it for two fixed texts (one key reused). */
  function manifestPlan(overrides: Record<string, unknown> = {}): Record<string, unknown> {
    return { schema: "project-config-manifest-text.v1", digest: "abc123", written: [], refused: [], skipped: [],
      keys: [{ file: "package.json", where: "contributes.commands[0].title", key: "command.open", text: "Open", line: 6, reused: false },
        { file: "package.json", where: "contributes.commands[1].title", key: "command.close", text: "Close", line: 7, reused: false }],
      changes: [{ file: "package.json", line: 6, before: '"title": "Open"', after: '"title": "%command.open%"' },
        { file: "package.json", line: 7, before: '"title": "Close"', after: '"title": "%command.close%"' },
        { file: "package.nls.json", line: 2, before: "", after: '"command.open": "Open"' },
        { file: "package.nls.json", line: 3, before: "", after: '"command.close": "Close"' }], ...overrides };
  }

  it("Fix Literal Text previews through the tool (no write), keeps the plan for the card, and answers every click", async () => {
    const memory = {};
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ json: manifestPlan() }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    // A preview only reads: the command is the tool's own, and the run is not a project write.
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "manifest-text", "--preview", "--json"]);
    assert.ok(!rec.runs[0].writesProject);
    const plan = overviewState(ctx).manifestText.plan;
    assert.equal(plan?.changes.length, 4, "the diff is in the state, so the card draws it inline");
    assert.equal(c.anchor!("previewManifestText", null, ctx), "manifestText");
    assert.equal(c.anchor!("writeManifestText", null, ctx), "manifestText");
    // Cancel drops the plan: the card returns to its one button.
    await c.handle("cancelManifestText", null, ctx);
    assert.equal(overviewState(ctx).manifestText.plan, null);
    // Nothing to move: the click ends in a plain line, not in silence.
    const none = fakeCtx(results(), { memory: {}, outcomes: [{ json: manifestPlan({ changes: [], keys: [] }) }] });
    await controllerWith(none.rec).handle("previewManifestText", null, none.ctx);
    assert.equal(overviewState(none.ctx).manifestText.plan, null);
    assert.equal(overviewState(none.ctx).manifestText.result?.level, "neutral");
    // A tool failure with no document is a red line with the log.
    const bad = fakeCtx(results(), { memory: {}, outcomes: [{ ok: false, code: 2, summary: "The tool stopped." }] });
    await controllerWith(bad.rec).handle("previewManifestText", null, bad.ctx);
    assert.equal(overviewState(bad.ctx).manifestText.result?.level, "problem");
  });

  it("Write Texts to Project sends the previewed digest, writes through the approval gate, and refreshes the notes", async () => {
    const memory = {};
    const written = manifestPlan({ written: ["package.nls.json", "package.json"] });
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ json: manifestPlan() }, { json: written }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    await c.handle("writeManifestText", null, ctx);
    assert.deepEqual(rec.runs[1].args, ["projconf", FOLDER, "manifest-text", "--apply", "--expect", "abc123", "--json"]);
    assert.ok(rec.runs[1].writesProject, "the run is marked as a project write, so the run service enforces its own gate");
    const state = overviewState(ctx).manifestText;
    assert.equal(state.plan, null, "a written plan is gone");
    assert.equal(state.result?.level, "ok");
    assert.equal(state.result?.line, "2 texts now point at package.nls.json. The notes refresh by themselves.");
    assert.ok(rec.requested.includes("project"), "the notes are checked again, so the fixed note goes away");
    // A click with no plan (stale, or after Cancel) runs nothing.
    const before = rec.runs.length;
    await c.handle("writeManifestText", null, ctx);
    assert.equal(rec.runs.length, before);
  });

  it("Write Texts to Project is refused before the tool is asked while changes are not allowed, and keeps the plan", async () => {
    const checks = results();
    checks.review = passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") });
    const memory = {};
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: manifestPlan() }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    await c.handle("writeManifestText", null, ctx);
    assert.equal(rec.runs.length, 1, "only the preview ran");
    const state = overviewState(ctx).manifestText;
    assert.equal(state.result?.level, "attention", "the line is yellow because Allow Changes in the card clears it");
    assert.ok(state.plan, "the diff stays so the owner can allow and write");
  });

  it("a write of files that changed since the preview drops the stale plan and says so in red", async () => {
    const memory = {};
    const stale = manifestPlan({ refused: [{ reason_key: "projconf.refused.changed", reason: "The package files changed since the preview. Preview again before writing." }] });
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ json: manifestPlan() }, { ok: false, code: 1, json: stale }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    await c.handle("writeManifestText", null, ctx);
    const state = overviewState(ctx).manifestText;
    assert.equal(state.plan, null);
    assert.equal(state.result?.level, "problem");
    assert.match(state.result?.line || "", /changed since the preview/);
  });

  it("a write refused for a missing digest drops the plan and offers Preview Again; a new preview clears it", async () => {
    const memory = {};
    const noDigest = manifestPlan({ refused: [{ reason_key: "projconf.refused.no_digest", reason: "Writing needs the digest of a preview. Preview first, then write that plan." }] });
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ json: manifestPlan() }, { ok: false, code: 1, json: noDigest }, { json: manifestPlan() }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    await c.handle("writeManifestText", null, ctx);
    let state = overviewState(ctx).manifestText;
    assert.deepEqual([state.plan, state.stale, state.result?.level], [null, true, "problem"]);
    // Preview Again is the same op as the first preview, and the plan returns with the stale flag cleared.
    await c.handle("previewManifestText", null, ctx);
    state = overviewState(ctx).manifestText;
    assert.deepEqual([!!state.plan, state.stale], [true, false]);
  });

  it("a plan with no digest is never sent to the tool: the write is dropped locally and the card offers Preview Again", async () => {
    const memory = {};
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ json: manifestPlan({ digest: "" }) }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    await c.handle("writeManifestText", null, ctx);
    assert.equal(rec.runs.length, 1, "only the preview ran; no --apply without a digest");
    const state = overviewState(ctx).manifestText;
    assert.deepEqual([state.plan, state.stale, state.result?.level], [null, true, "problem"]);
  });

  it("a write of files that changed since the preview also marks the plan stale", async () => {
    const memory = {};
    const stale = manifestPlan({ refused: [{ reason_key: "projconf.refused.changed", reason: "The package files changed since the preview. Preview again before writing." }] });
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ json: manifestPlan() }, { ok: false, code: 1, json: stale }] });
    const c = controllerWith(rec);
    await c.handle("previewManifestText", null, ctx);
    await c.handle("writeManifestText", null, ctx);
    assert.equal(overviewState(ctx).manifestText.stale, true);
    await c.handle("cancelManifestText", null, ctx);
    assert.equal(overviewState(ctx).manifestText.stale, false);
  });

  it("the tab declares the control for the tool's manifest-text function", () => {
    assert.ok(CONTROLS.some((x) => x.fn === "projconf.manifest_text" && x.gate === "write"));
    assert.equal(inventoryEntry("projconf.manifest_text")?.reach, "control");
  });

  it("a refused settings change says why in red", async () => {
    const memory = {};
    const { ctx, rec } = fakeCtx(results(), { memory, outcomes: [{ ok: false, code: 1, json: fixture("project-config-change.refused.json") }] });
    await controllerWith(rec).handle("addLanguage", { locale: "nl" }, ctx);
    assert.equal(overviewState(ctx).result?.level, "problem");
  });

  // Plan 6b and 9.8: the save keeps a backup of what it changes and names the run, so it writes on its click.
  it("Save to Project writes on its click and offers Undo of that save; a refusal says why", async () => {
    const checks = results();
    checks.projconf = passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"),
      save_preview: { diff: fixture<{ diff: [] }>("project-config-save.preview.json").diff, refused: [] } });
    const memory = {};
    const written = { ...fixture<Record<string, unknown>>("project-config-save.written.json"), backup_run: "projconf-save-20261204T000000Z-abcd1234" };
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: written }] });
    await controllerWith(rec).handle("save", null, ctx);
    assert.equal(rec.confirms.length, 0, "no question first");
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "save", "--apply", "--json"]);
    const line = overviewState(ctx).saveResult!;
    assert.equal(line.level, "ok");
    assert.equal(line.undo!.text, "The settings before this save are kept as a backup.");
    const undo = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!["undo:save"],
      outcomes: [{ json: { schema: "restore.v1", kind: "files", restored: 2, refused_reason: null, summary: "x" } }] });
    await controllerWith(rec).confirm!("tok:undo:save", undo.ctx);
    assert.deepEqual(rec.runs[1].args, ["restore", "my_app", "--run", "projconf-save-20261204T000000Z-abcd1234", "--apply", "--json"]);
    assert.match(overviewState(ctx).saveResult!.undo!.text, /back as they were before the save/);
    // A refused save says why on the bar, and offers no Undo.
    const refused = fakeCtx(checks, { outcomes: [{ ok: false, code: 1, json: fixture("project-config-save.refused.json") }] });
    await controllerWith(refused.rec).handle("save", null, refused.ctx);
    assert.equal(overviewState(refused.ctx).saveResult?.level, "problem");
    assert.equal(overviewState(refused.ctx).saveResult?.undo, undefined);
  });

  it("Choose Translation File uses the picker and keeps only a file inside the project", async () => {
    const outside = fakeCtx(results("project-check.no-files.json"), { picked: "C:\\elsewhere\\app_en.arb" });
    await controllerWith(outside.rec).handle("pickSource", null, outside.ctx);
    assert.equal(outside.rec.runs.length, 0);
    assert.equal(overviewState(outside.ctx).result?.level, "problem");
    const inside = fakeCtx(results("project-check.no-files.json"), { picked: path.join(FOLDER, "lib", "l10n", "app_en.arb") });
    await controllerWith(inside.rec).handle("pickSource", null, inside.ctx);
    assert.deepEqual(inside.rec.runs[0].args.slice(3), ["--op", "set-source", "--value", "lib/l10n/app_en.arb", "--json"]);
    const cancelled = fakeCtx(results("project-check.no-files.json"), { picked: null });
    await controllerWith(cancelled.rec).handle("pickSource", null, cancelled.ctx);
    assert.equal(cancelled.rec.runs.length, 0);
    assert.ok(cancelled.rec.refreshes > 0, "a cancelled picker still ends the busy look");
  });

  it("Use This File names the English files it took off the list and offers Undo", async () => {
    const changed = { ...fixture<Record<string, unknown>>("project-config-change.ok.json"), removed: ["assets/en.json"], backup_run: "projconf-change-r2" };
    const t = fakeCtx(results("project-check.no-files.json"), { picked: path.join(FOLDER, "lib", "l10n", "app_en.arb"),
      outcomes: [{ ok: true, json: changed }] });
    await controllerWith(t.rec).handle("pickSource", null, t.ctx);
    const result = overviewState(t.ctx).result!;
    assert.match(result.line, /Taken off the settings list: assets\/en\.json\./);
    assert.ok(result.undo, "the change can be taken back");
  });

  it("Check Every Project runs for everyone, developer functions or not (gap 18)", async () => {
    const user = fakeCtx(results());
    await controllerWith(user.rec).handle("checkAll", null, user.ctx);
    assert.deepEqual(user.rec.runs[0].args, ["scan"]);
    const dev = fakeCtx(results(), { dev: true });
    await controllerWith(dev.rec).handle("checkAll", null, dev.ctx);
    assert.deepEqual(dev.rec.runs[0].args, ["scan"]);
    assert.equal(overviewState(dev.ctx).devResult?.line, "Every project was checked.");
  });

  it("Check Every Project with every project excluded says nothing was checked, with the way to This PC > Projects", async () => {
    // The run as the run service words it: exit 0 with the tool's notice.
    const cause = causeText(t, { code: "none_included", facts: {} }, "reports");
    const { ctx, rec } = fakeCtx(results(), { dev: true, outcomes: [{ cause, summary: `${cause.line} ${cause.fix}` }] });
    await controllerWith(rec).handle("checkAll", null, ctx);
    const result = overviewState(ctx).devResult;
    assert.equal(result?.level, "attention");
    assert.match(result!.line, /^Nothing was checked: every project has Background set to Off\./);
    assert.deepEqual(result!.action, { label: "Open Projects", tab: "projects" });
    // Nothing is said at the top of the screen: the line sits in the card of the button.
    assert.equal(overviewState(ctx).result, null);
  });

  it("a result line can be closed on its own", async () => {
    const memory = {};
    const { ctx, rec } = fakeCtx(results(), { memory, picked: "C:\\elsewhere\\x.arb" });
    const c = controllerWith(rec);
    await c.handle("pickSource", null, ctx);
    assert.ok(overviewState(ctx).result);
    await c.handle("dismiss", { target: "general" }, ctx);
    assert.equal(overviewState(ctx).result, null);
  });
});

/** The usual results with a Review check that says writes are not allowed. */
function notApproved(readOnly = false): Partial<Record<CheckKind, CheckResult>> {
  const unsaved = { ...fixture<ProjectConfig>("project-config.unsaved.json"), save_preview:
    fixture<ProjectConfig["save_preview"]>("project-config-save.preview.json") };
  return { ...results(), projconf: passed("projconf", unsaved),
    review: passed("review", { approval: { approved: false, name: "my_app", ...(readOnly ? { protected: true } : {}) },
      exportFolder: path.join(FOLDER, "reports") }) };
}

describe("overview and the project's write approval", () => {
  it("not approved: write cards and menu items are blocked, and every write click is refused visibly", async () => {
    const checks = notApproved();
    const memory: Record<string, unknown> = {};
    const s = stateOf(checks);
    assert.equal(s.approval, "needed");
    // Only Repairs writes from Overview; Few texts left hands over to Translate (UI plan 4.6).
    assert.deepEqual(s.cards.filter((c) => c.blocked).map((c) => c.id), ["repairs"]);
    assert.ok(s.languages.every((r) => !r.menu.some((m) => ["repair", "retranslate_broken"].includes(m))));
    const { ctx, rec } = fakeCtx(checks, { memory });
    const controller = controllerWith(rec);
    await controller.handle("card", { id: "repairs" }, ctx);
    await controller.handle("save", null, ctx);
    await controller.handle("repairLanguage", { locale: "de" }, ctx);
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    assert.match(overviewState(fakeCtx(checks, { memory }).ctx).saveResult!.line, /use Allow Changes on this screen or the switch on \[Setup > Languages\]\(tab:languages#files\)/);
  });

  // Hardening (review): Add to Project Languages is offered without the approval because `projconf change`
  // writes only the tool's own copy; the project file changes only through Save, which has its own gate.
  // If Add ever became a project write (an --apply, a save, or a request marked as writing the project),
  // this test fails, and the row would need Allow Changes again. The Python side is pinned by
  // test_projconf.py (ChangeTests: the project folder stays byte for byte the same).
  it("not approved: Add to Project Languages still runs, as a change to the tool's copy only", async () => {
    const checks = notApproved();
    const ar = stateOf(checks).languages.find((l) => l.locale === "ar")!;
    assert.equal(ar.listed, "disk_only");
    assert.deepEqual(ar.menu, ["add_to_list"], "the approval holds Add back nowhere");
    const { ctx, rec } = fakeCtx(checks, { outcomes: [{ json: fixture("project-config-change.ok.json") }] });
    await controllerWith(rec).handle("menu", { locale: "ar", item: "add_to_list" }, ctx);
    assert.equal(rec.confirms.length, 0, "no question: nothing in the project is written");
    assert.equal(rec.runs.length, 1);
    const run = rec.runs[0];
    assert.deepEqual(run.args, ["projconf", FOLDER, "change", "--op", "add-locale", "--value", "ar", "--json"]);
    assert.ok(!run.args.some((a) => a === "--apply" || a === "save"), "a change, never a save");
    assert.notEqual(run.writesProject, true, "the request does not write the project");
    assert.equal(run.writesLocales, undefined);
  });

  // Fix: Remove Language ran on an unapproved project (tool copy only), but its Undo answered "Allow changes to
  // this project first", although restore needs no approval for a settings-copy run.
  it("not approved: the Undo of Remove Language runs, as the change itself did", async () => {
    const checks = notApproved();
    const memory = {};
    const removed = { ...fixture<Record<string, unknown>>("project-config-change.ok.json"), backup_run: "projconf-change-r1" };
    const { ctx, rec } = fakeCtx(checks, { memory, outcomes: [{ json: removed }] });
    await controllerWith(rec).handle("menu", { locale: "de", item: "remove_language" }, ctx);
    assert.equal(rec.runs.length, 1);
    // Drawing the line issues the Undo button's token, as a redraw does.
    assert.ok(overviewState(ctx).languages.find((l) => l.locale === "de")!.result!.undo!.token);
    const undo = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!["undo:lang:de"],
      outcomes: [{ json: { schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "x" } }] });
    await controllerWith(rec).confirm!("tok:undo:lang:de", undo.ctx);
    assert.deepEqual(rec.runs[1].args, ["restore", "my_app", "--run", "projconf-change-r1", "--apply", "--json"]);
    assert.equal(overviewState(fakeCtx(checks, { memory }).ctx).languages.find((l) => l.locale === "de")!.result!.undo!.text,
      "Undone: German is back in the project's languages.");
  });

  it("Allow Changes is one click: no confirm bar, the approval is recorded and checked again", async () => {
    const checks = notApproved();
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    const s = overviewState(ctx);
    assert.deepEqual(s.approvalSwitch, { allowed: false, token: "tok:approval" });
    // The op alone (no click) never records anything and opens no bar.
    await controllerWith(rec).handle("approveProject", null, ctx);
    assert.equal(rec.confirms.length + rec.runs.length, 0);
    // The button's token, sent back from the click, is the act.
    const clicked = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!.approval }).ctx;
    await controllerWith(rec).confirm!("tok:approval", clicked);
    assert.equal(rec.confirms.length, 0);
    assert.deepEqual(rec.runs[0].args, ["projects", "approve", "my_app", "--yes"]);
    assert.equal(rec.runs[0].resultInTab, true);
    assert.ok(rec.requested.includes("review") && rec.requested.includes("projconf"));
    // No green "are allowed" box: the approval row says it (one fact, once), and the screen flips to
    // the allowed state at once, before the re-audit has answered (the Review result is unchanged here).
    const after = overviewState(fakeCtx(checks, { memory }).ctx);
    assert.equal(after.approvalResult, null);
    assert.equal(after.approvalSwitch!.allowed, true);
    assert.equal(after.approval, "ok_or_unknown");
  });

  it("allowed shows Disallow Changes, and its one click takes the approval back", async () => {
    const checks = { ...results(), review: passed("review", { approval: { approved: true, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") }) };
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    assert.deepEqual(overviewState(ctx).approvalSwitch, { allowed: true, token: "tok:approval" });
    const clicked = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!.approval }).ctx;
    await controllerWith(rec).confirm!("tok:approval", clicked);
    assert.deepEqual(rec.runs[0].args, ["projects", "revoke", "my_app"]);
    // Success adds no second line; the button is back to Allow Changes straight away.
    const after = overviewState(fakeCtx(checks, { memory }).ctx);
    assert.equal(after.approvalResult, null);
    assert.equal(after.approvalSwitch!.allowed, false);
  });

  it("a refused approval shows the tool's reason once, on the approval line", async () => {
    const checks = notApproved();
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    overviewState(ctx);
    const reason = "Refused: an approval is the owner's own act and is never given from an agent session (CLAUDECODE).";
    const clicked = fakeCtx(checks, { rec, memory, clicked: true, confirmData: rec.oneClicks!.approval,
      outcomes: [{ ok: false, code: 2, summary: "The run did not finish. Open the log for details.", message: reason }] }).ctx;
    await controllerWith(rec).confirm!("tok:approval", clicked);
    const result = overviewState(fakeCtx(checks, { memory }).ctx).approvalResult!;
    assert.equal(result.level, "problem");
    assert.equal(result.line, reason);
    assert.equal(result.ref, "ref:L.log");
  });

  it("a write confirmed after the approval was lost does not run", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(results(), { memory });
    // Retranslate is the row's write that asks first (translating missing texts hands over to Translate).
    await controllerWith(rec).handle("menu", { locale: "de", item: "retranslate_broken" }, ctx);
    assert.equal(rec.confirms.length, 1);
    await clickConfirm(notApproved(), rec, memory);
    assert.equal(rec.runs.length, 0);
  });

  // UI guide 7.11: translating can never write a read-only project, so no control on this tab offers it.
  it("read-only offers no Translate anywhere on the tab", async () => {
    const checks = notApproved(true);
    const state = stateOf(checks);
    assert.notEqual(state.primary?.kind, "translate_missing");
    assert.ok(state.languages.every((r) => !r.menu.includes("translate_missing")));
    assert.ok(state.cards.filter((c) => c.id === "finish").every((c) => c.blocked));
    // A click drawn earlier opens nothing.
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks);
    // A token-less Allow Changes click answers with the read-only sentence as a neutral line, not a warning.
    const stale = fakeCtx(checks, { memory });
    await controllerWith(stale.rec).handle("approveProject", null, stale.ctx);
    const line = stateOf(checks, { memory }).approvalResult!;
    assert.deepEqual([line.level, line.line], ["neutral", "Saropa Translate never changes this project."]);
    await controllerWith(rec).handle("translateLanguage", { locale: "de" }, ctx);
    assert.equal(rec.runs.length, 0);
    // Not yet allowed is different: Translate stays, since the Translate tab asks for the approval.
    assert.ok(stateOf(notApproved()).languages.some((r) => r.menu.includes("translate_missing")));
  });

  it("read-only has nothing to allow", async () => {
    const checks = notApproved(true);
    assert.equal(stateOf(checks).approval, "read_only");
    const { ctx, rec } = fakeCtx(checks);
    await controllerWith(rec).handle("approveProject", null, ctx);
    assert.equal(rec.confirms.length, 0);
  });
});

describe("overview screenshot fixtures (test/fixtures/overview/<state>)", () => {
  // The view each folder must give, so a screenshot of a folder shows the state its name promises.
  const EXPECTED: Record<string, OverviewState["view"]> = {
    "first-check": "first_check", "no-python": "unavailable", "old-python": "unavailable", "no-folder": "unavailable",
    "no-files": "no_files", "only-english": "only_english", attention: "result", rechecking: "result", running: "result",
    done: "result", clean: "result", large: "result", unsaved: "result", failed: "failed", "failed-first": "failed",
    confirm: "result", "card-running": "result", results: "result", "not-approved": "result", "read-only": "result",
  };

  it("every state folder loads in fixture mode and gives its view", () => {
    const root = path.join(FIXTURES, "overview");
    const folders = fs.readdirSync(root).sort();
    assert.deepEqual(folders, Object.keys(EXPECTED).sort());
    for (const name of folders) {
      const dir = path.join(root, name);
      const loaded = loadFixtures({ [FIXTURE_ENV]: dir }, (f) => (fs.existsSync(f) ? fs.readFileSync(f, "utf8") : null), new Date());
      assert.ok(loaded, name);
      // A whole view model in tabs/overview.json is sent as is; otherwise the controller builds it from the checks.
      // W9: Overview is no tab any more, so fixture mode no longer loads tabs/overview.json; the test reads it itself.
      const whole = path.join(dir, "tabs", "overview.json");
      const state = (fs.existsSync(whole) ? JSON.parse(fs.readFileSync(whole, "utf8")) as OverviewState : undefined)
        || overviewState(fakeCtx(Object.fromEntries(loaded!.checks) as Partial<Record<CheckKind, CheckResult>>).ctx);
      assert.equal(state.view, EXPECTED[name], name);
    }
  });
});

describe("screen host: one tab opens another with a focus (TabContext.open and focus)", () => {
  it("stores the focus with a growing number, opens the target's screen and sends its state", async () => {
    const posted: { section: string; msg: { type: string; tab?: string } }[] = [];
    const created: string[] = [];
    const seen: unknown[] = [];
    const scheduler = {
      get: () => null, request: () => undefined, requestIfStale: () => undefined, isRunning: () => false, progress: () => null,
      onResult: () => ({ dispose: () => undefined }), onProgress: () => ({ dispose: () => undefined }), setVisible: () => undefined,
      // The host's header asks whether a missing tool blocks the check before it reads a result; nothing is blocked here.
      blockedBy: () => null,
    } as unknown as Scheduler;
    // Overview opens Problems with a language; Problems reads the hand-over through ctx.focus().
    // W9: Overview is no tab any more; Reports (same section as Problems) stands in as the linking tab. Not Issues:
    // opening Issues now opens Problems at its History filter, so Problems would already be the tab on screen.
    const linker: TabController = { id: "reports", section: "audit", checks: [], controls: [], count: () => null,
      state: () => ({}), handle: async (_op, args, ctx) => { ctx.open!("problems", args); } };
    const reader: TabController = { id: "problems", section: "audit", checks: [], controls: [], count: () => null,
      state: (ctx) => { seen.push(ctx.focus!()); return {}; }, handle: async () => undefined };
    const host = new ScreenHost({
      t, scheduler, runs: { state: () => null } as unknown as RunService, services: {} as ServiceRouter,
      factory: { create: (section, _title, events) => {
        created.push(section);
        const handle = { post: (msg: { type: string; tab?: string }) => posted.push({ section, msg }), reveal: () => undefined, visible: true, dispose: () => undefined };
        // The screen says ready at once, so the host sends to it.
        setImmediate(() => events.message({ type: "ready" }));
        return handle;
      } },
      project: () => ({ name: "p", folder: FOLDER }), dev: () => false, translation: true, options: () => ({}), strings: () => ({}), lang: "en",
      openFile: () => undefined, executeCommand: () => undefined, newId: () => "id", fixtures: null, log: () => undefined,
      controllers: (tab) => (tab === "reports" ? linker : tab === "problems" ? reader : linker),
    });
    host.open("reports");
    await new Promise((r) => setImmediate(r));
    await host.message("audit", { type: "op", tab: "reports", op: "go", args: { locale: "de" } });
    await host.message("audit", { type: "op", tab: "reports", op: "go", args: { locale: "fr" } });
    assert.deepEqual(created, ["audit"], "the same screen is reused");
    assert.ok(posted.some((p) => p.msg.type === "activate" && p.msg.tab === "problems"));
    const values = seen.filter(Boolean) as { seq: number; value: unknown }[];
    assert.deepEqual(values.at(-1), { seq: 2, value: { locale: "fr" } });
    host.projectChanged();
    assert.equal(seen.at(-1), null, "a new project forgets the hand-over");
  });
});

describe("overview handover fixes", () => {
  it("the all-clean primary opens Translate > Finish, where the commit check lives", async () => {
    const clean = { ...results("project-check.clean.json"), history: passed("history", { name: "my_app", progress: null, bad: null }),
      review: undefined as unknown as CheckResult };
    const { ctx, rec } = fakeCtx(clean);
    await controllerWith(rec).handle("primary", null, ctx);
    assert.deepEqual(rec.opened.map((o) => o.tab), ["finish"]);
  });

  it("with translation runs off, missing texts alone give a neutral headline and no translate primary", () => {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const only = { ...check, totals: { ...check.totals, broken: 0, warnings: 0 } };
    assert.equal(primaryOf(only, false), null);
    assert.equal(stateOf({ ...results(), project: passed("project", only) }, { translation: false }).level, "neutral");
    assert.equal(stateOf({ ...results(), project: passed("project", only) }).level, "attention");
  });

  it("Add to Settings from the notes card reports in that card", async () => {
    const checks = results();
    const config = fixture<ProjectConfig>("project-config.ok.json");
    checks.projconf = passed("projconf", { ...config, save_preview: null,
      detected: { ...config.detected, unlisted: [{ file: "package.nls.json" }] } } as unknown as ProjectConfig);
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(checks, { memory });
    const c = controllerWith(rec);
    assert.equal(c.anchor!("addResource", { file: "package.nls.json", target: "notes" }, ctx), "notes");
    assert.equal(c.anchor!("addResource", { file: "package.nls.json" }, ctx), "general");
    await c.handle("addResource", { file: "package.nls.json", target: "notes" }, ctx);
    assert.ok(overviewState(ctx).notesResult);
    assert.equal(overviewState(ctx).result, null);
  });
});
