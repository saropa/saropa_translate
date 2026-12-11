/*
 * Setup > Languages (src/screens/tabs/languages.ts and dashboard/js/screens/tabs/languages.js, UI plan 4.3a):
 * the state it builds from the check fixtures, the clicks it hands to Overview's and Translate's actions,
 * the read-only background runs (owner ruling: set on the Projects page), the shared text list place, and
 * what the screen draws. Every run goes to a fake ctx.run, so no process starts, no model runs and nothing
 * is written (repo rules: test with fakes; never the owner go-ahead outside a confirm click).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, PrereqData, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { GEAR_OPTIONS, SECTION_TABS, TabId } from "../../src/screens/protocol";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, KeptStore, TabContext } from "../../src/screens/tab";
import { LanguagesState, controller, languagesState } from "../../src/screens/tabs/languages";
import { manifestPlace } from "../../src/screens/tabs/manifestPlace";
import { patternsForPick, runBeforeSteps } from "../../src/screens/tabs/afterRunSteps";
import { keptKey } from "../../src/git/finishModel";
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

/** A kept store over a plain object, as VS Code's global state would hold it. */
function keptStore(): KeptStore {
  const all: Record<string, unknown> = {};
  return { get: (key) => all[key], set: (key, value) => { if (value === undefined) { delete all[key]; } else { all[key] = value; } } };
}

/** A fake tab context over check results; runs succeed. */
function fakeCtx(checks: Partial<Record<CheckKind, CheckResult>>, opts: {
  memory?: Record<string, unknown>; rec?: Rec; clicked?: boolean; confirmData?: unknown; picked?: string | null; kept?: KeptStore;
  tab?: TabId;
} = {}): { ctx: TabContext; rec: Rec } {
  const rec: Rec = opts.rec || { runs: [], confirms: [], opened: [], refreshes: 0 };
  const ctx: TabContext = {
    t, tab: opts.tab || "languages", project: { name: "my_app", folder: FOLDER }, dev: false, translation: true,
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
    kept: opts.kept,
  };
  return { ctx, rec };
}

describe("languages controller", () => {
  it("is second in Setup, after Engines; the optional Compare Models is last (W10)", () => {
    assert.deepEqual(SECTION_TABS.setup, ["engines", "languages", "settings", "projects", "benchmark"]);
  });

  // W10: Choose English File… on the Translate home and Setup > Engine opens this page with { pick: "source" }.
  it("opened with pick source, runs VS Code's picker and sets the chosen English file; other focus does nothing", async () => {
    const { ctx, rec } = fakeCtx(results(), { picked: path.join(FOLDER, "lib", "l10n", "app_en.arb") });
    controller.focus!({ pick: "source" }, ctx);
    // The focus call returns at once; the picker and the change run on.
    await new Promise((resolve) => setImmediate(resolve));
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(rec.runs.at(-1)!.args.slice(2, 6), ["change", "--op", "set-source", "--value"]);
    assert.equal(rec.runs.at(-1)!.args[6], "lib/l10n/app_en.arb");
    const other = fakeCtx(results());
    controller.focus!({ locale: "de" }, other.ctx);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(other.rec.runs.length, 0);
  });

  it("lists the languages by name with their share, the texts still to do and the text list place found", () => {
    const s: LanguagesState = languagesState(fakeCtx(results()).ctx);
    assert.equal(s.view, "result");
    assert.equal(s.languages.length, 8);
    assert.deepEqual(s.languages.map((r) => r.name), [...s.languages.map((r) => r.name)].sort((a, b) => a.localeCompare(b)));
    // 6 of 1380 missing: 99.56% is shown as 99, never rounded up to look done.
    assert.equal(s.languages[0].complete, 99);
    assert.equal(s.missing, 48);
    assert.deepEqual(s.place.found, { folder: "lib/l10n", template: "lib/l10n/app_en.arb" });
    assert.deepEqual(s.place.chosen, { folder: null, template: null });
    assert.equal(s.place.flutter, true);
  });

  // The per-language plural and ordinal checks come from projconf's plural_checks; a tag it leaves out, or an
  // older tool without the field, claims nothing (null), so the row never shows a guessed check.
  it("carries each language's plural and ordinal checks, null when the tool did not say", () => {
    const base = results();
    const conf = fixture<ProjectConfig>("project-config.ok.json");
    const checks: Record<string, { plural: boolean; ordinal: boolean }> = { ...conf.plural_checks!, de: { plural: true, ordinal: false } };
    delete checks.ja;
    const s = languagesState(fakeCtx({ ...base, projconf: passed("projconf", { ...conf, plural_checks: checks, save_preview: null }) }).ctx);
    const by = (locale: string) => s.languages.find((r) => r.locale === locale)!;
    assert.deepEqual(by("fr").checks, { plural: true, ordinal: true });
    assert.deepEqual(by("de").checks, { plural: true, ordinal: false });
    assert.equal(by("ja").checks, null);
    const older = { ...conf, save_preview: null } as ProjectConfig;
    delete older.plural_checks;
    const o = languagesState(fakeCtx({ ...base, projconf: passed("projconf", older) }).ctx);
    assert.ok(o.languages.every((r) => r.checks === null));
  });

  it("adds a language from the tool's list through Overview's change, and refuses one it does not offer", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("addLanguage", { locale: "ar" }, ctx);
    assert.equal(rec.runs.length, 1);
    assert.ok(rec.runs[0].args.includes("add-locale") && rec.runs[0].args.includes("ar"), rec.runs[0].args.join(" "));
    await controller.handle("addLanguage", { locale: "xx-made-up" }, ctx);
    assert.equal(rec.runs.length, 1, "nothing runs for a language the tool does not offer");
  });

  // Plan 6b and 9.8: removing changes only the tool's copy, which is backed up, so it runs on its click with Undo.
  it("removes on its click, in the row's own place, with no question first", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(results(), { memory });
    await controller.handle("removeLanguage", { locale: "de" }, ctx);
    assert.equal(rec.confirms.length, 0);
    assert.equal(controller.anchor!("removeLanguage", { locale: "de" }, ctx), "lang:de");
    assert.equal(rec.runs.length, 1);
    assert.ok(rec.runs[0].args.includes("remove-locale") && rec.runs[0].args.includes("de"), rec.runs[0].args.join(" "));
  });

  it("shows background runs read-only (E1): no control, and an op naming E1 saves nothing; E3 stays this page's", async () => {
    const { ctx, rec } = fakeCtx(results());
    const s = languagesState(ctx);
    assert.equal(s.runSettings?.active ?? null, null);
    const before = rec.refreshes;
    await controller.handle("runSetting", { id: "E1", on: true }, ctx);
    assert.equal(rec.runs.length, 0);
    assert.equal(rec.refreshes, before + 1, "the click still ends in a redraw");
    // Owner ruling: whether a project takes part is set on the Projects page; its languages (E3) are set here.
    assert.ok(!controller.controls.some((c) => c.fn === "projects.set_active"));
    assert.ok(controller.controls.some((c) => c.fn === "projects.set_locales"));
    assert.equal(controller.anchor!("projectSetting", { id: "E3" }, ctx), "settings");
    assert.equal(controller.anchor!("projectSetting", { id: "D12" }, ctx), "regional");
  });

  it("a text list place chosen here is the one Translate's Update Flutter Text List reads", async () => {
    const kept = keptStore();
    const { ctx } = fakeCtx(results(), { kept, picked: "D:\\src\\my_app\\lib\\i18n" });
    await controller.handle("manifestFolder", null, ctx);
    assert.equal(languagesState(ctx).place.chosen.folder, "D:\\src\\my_app\\lib\\i18n");
    assert.match(languagesState(ctx).placeNote, /Saved/);
    // Translate has its own tab memory, but the same kept store.
    const translateCtx = fakeCtx(results(), { kept, tab: "translate" }).ctx;
    assert.equal(manifestPlace(translateCtx).folder, "D:\\src\\my_app\\lib\\i18n");
    await controller.handle("manifestReset", null, ctx);
    assert.equal(manifestPlace(translateCtx).folder, null);
  });

  it("a cancelled picker changes nothing and says so", async () => {
    const { ctx } = fakeCtx(results(), { kept: keptStore(), picked: null });
    await controller.handle("manifestTemplate", null, ctx);
    assert.deepEqual(languagesState(ctx).place.chosen, { folder: null, template: null });
    assert.match(languagesState(ctx).placeNote, /Nothing chosen/);
  });

  // The Git card: the two choices the automatic commit after review reads, saved per project (Finish shows them).
  it("the Git card saves the two choices per project, Off by default, and says when it cannot save", async () => {
    const kept = keptStore();
    const { ctx } = fakeCtx(results(), { kept });
    assert.deepEqual(languagesState(ctx).git, { commitAfterReview: false, pushAfterCommit: false, canSave: true, saveFailed: false });
    await controller.handle("gitSetting", { key: "commitAfterReview", on: true }, ctx);
    assert.deepEqual(kept.get(keptKey("settings", FOLDER)), { commitAfterReview: true, pushAfterCommit: false });
    assert.equal(languagesState(ctx).git.commitAfterReview, true);
    await controller.handle("gitSetting", { key: "rm -rf", on: true }, ctx);
    assert.equal(languagesState(ctx).git.saveFailed, true);
    assert.equal(controller.anchor!("gitSetting", null, ctx), "git");
    // Without a store the switches are shown as they are and cannot save.
    assert.equal(languagesState(fakeCtx(results()).ctx).git.canSave, false);
  });

  // UI plan 9.5: a project with no list of its own starts from the default languages; Keep makes them its own.
  it("Keep runs use-default-languages only while the list comes from the defaults, and says what happened", async () => {
    const fromDefaults = (): Partial<Record<CheckKind, CheckResult>> => {
      const r = results();
      const pc = r.projconf!.data as ProjectConfig;
      return { ...r, projconf: passed("projconf", { ...pc, config: { ...pc.config, locales_from_defaults: true } }) };
    };
    assert.equal(languagesState(fakeCtx(results()).ctx).fromDefaults, false);
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(fromDefaults(), { memory });
    assert.equal(languagesState(ctx).fromDefaults, true);
    assert.equal(controller.anchor!("keepDefaults", null, ctx), "list");
    await controller.handle("keepDefaults", null, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "use-default-languages", "--value", "keep", "--json"]);
    assert.ok(!rec.runs[0].ownerGo);
    assert.equal(languagesState(ctx).defaultsNote?.level, "ok");
    // Already the project's own list: nothing runs, the list is read again.
    const own = fakeCtx(results());
    await controller.handle("keepDefaults", null, own.ctx);
    assert.equal(own.rec.runs.length, 0);
  });

  it("Translate {n} Texts opens Translate and starts nothing", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("openTranslate", null, ctx);
    assert.deepEqual(rec.opened, ["translate"]);
    assert.equal(rec.runs.length, 0);
  });
});

/** The usual results as saropa.com sends them: one page-texts set with its counts, and two names kept in English. */
function siteResults(): Partial<Record<CheckKind, CheckResult>> {
  const r = results();
  const pc = r.projconf!.data as ProjectConfig;
  const site = { name: "site", adapter: "html_tm", source: "i18n/catalogs/*.en.json", pattern: "i18n/tm/{file_tag}.json",
    locales: ["de"], catalogs: "i18n/catalogs/*.en.json", pages: 42, texts: 19535 };
  return { ...r, projconf: passed("projconf", { ...pc, detected: { ...pc.detected, resources: [site] },
    config: { ...pc.config, dnt_terms: ["Saropa", "Flutter"] } }) };
}

describe("languages: saropa.com support", () => {
  it("names the page texts with their folder and counts; no line for any other project", () => {
    assert.deepEqual(languagesState(fakeCtx(siteResults()).ctx).pageTexts, { folder: "i18n/catalogs", pages: 42, texts: 19535 });
    assert.equal(languagesState(fakeCtx(results()).ctx).pageTexts, null);
  });

  it("lists the names kept in English; Add Name and the remove x change the tool's copy in the names card", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(siteResults(), { memory });
    assert.deepEqual(languagesState(ctx).dnt?.terms, ["Saropa", "Flutter"]);
    assert.equal(controller.anchor!("addDnt", { term: "Isar" }, ctx), "dnt");
    await controller.handle("addDnt", { term: " Isar " }, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-dnt", "--value", "Isar", "--json"]);
    assert.ok(!rec.runs[0].ownerGo);
    // An add shows in the list itself: no line repeats it.
    assert.equal(languagesState(ctx).dnt?.note, null);
    await controller.handle("removeDnt", { term: "Flutter" }, ctx);
    assert.deepEqual(rec.runs[1].args, ["projconf", FOLDER, "change", "--op", "remove-dnt", "--value", "Flutter", "--json"]);
    // A removal leaves no row, so its line says it and offers Undo (adds the name back).
    assert.equal(languagesState(ctx).dnt?.note?.undo, "Flutter");
  });

  it("an empty name runs nothing and says what to do", async () => {
    const { ctx, rec } = fakeCtx(siteResults(), { memory: {} });
    await controller.handle("addDnt", { term: "  " }, ctx);
    assert.equal(rec.runs.length, 0);
    assert.equal(languagesState(ctx).dnt?.note?.level, "problem");
  });

  it("draws the page texts line and the names card with a remove x per name and Add Name, one primary only", () => {
    const s = screen({ ...languagesState(fakeCtx(siteResults()).ctx), confirm: null });
    assert.deepEqual(s.errors, []);
    const text = s.root.textContent;
    assert.ok(text.includes("Page texts: 42 pages, 19,535 texts") && text.includes("i18n/catalogs"), "page texts line");
    assert.ok(text.includes("Names kept in English") && text.includes("Saropa"), "names card");
    assert.equal(s.buttons("Add Name").length, 1);
    const remove = s.root.findAll((e) => e.tagName === "button" && e.getAttribute("aria-label") === "Stop keeping Flutter in English");
    assert.equal(remove.length, 1);
    remove[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "removeDnt", args: { term: "Flutter" } });
    assert.equal(s.primaries().length, 1);
  });
});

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

describe("languages: after translation finishes", () => {
  it("lists the steps with one-click tokens only for a step that can be undone, and marks a preset already added", () => {
    const s = languagesState(fakeCtx(withSteps()).ctx).afterRun;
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
    assert.equal(rec.confirms[0].anchor, "after:regen");
    assert.match(rec.confirms[0].text, /python regen\.py/);
    const click = fakeCtx(withSteps(), { memory, rec, clicked: true, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "enable", "regen", "--json"]);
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
    const click = fakeCtx(withSteps(), { memory, rec, clicked: true, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "run", "publish", "--confirm-irreversible", "--json"]);
    assert.equal(rec.runs[0].writesProject, true);
    assert.ok(!rec.runs[0].ownerGo);
    const stale = fakeCtx(withSteps(), { memory, clicked: true,
      confirmData: { kind: "afterRun", action: "run", name: "publish", command: "python other.py" } });
    await controller.confirm!("c2", stale.ctx);
    assert.equal(stale.rec.runs.length, 0);
    assert.match(languagesState(stale.ctx).afterRun.steps[1].result?.line || "", /changed since it was shown/);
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
    await controller.handle("afterAdd", { name: "", command: "x" }, ctx);
    assert.equal(rec.runs.length, 1);
    assert.match(languagesState(ctx).afterRun.result?.line || "", /Type a name and a command/);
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

describe("languages: project scripts (18b)", () => {
  it("lists the default, each install with its version and path, and Browse; shows when and the folder", () => {
    const s = languagesState(fakeCtx(withScript()).ctx).afterRun.steps[0];
    assert.equal(s.kind, "script");
    assert.equal(s.when, "check");
    assert.equal(s.cwd, "tools");
    assert.deepEqual(s.pythons.map((o) => [o.value, o.selected]), [["default", true],
      ["D:\\Tools\\Python\\Python314\\python.exe", false], ["C:\\Python312\\python.exe", false], ["browse", false]]);
    assert.match(s.pythons[2].label, /^Python 3\.12\.4 · C:\\Python312\\python\.exe$/);
  });

  it("a browsed Python not in the scan is still listed and selected", () => {
    const s = languagesState(fakeCtx(withScript({ chosen: true, path: "E:\\py\\python.exe", version: "3.11.2" })).ctx).afterRun.steps[0];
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
    assert.match(languagesState(ctx).afterRun.result?.line || "", /Choose the script's file/);
    // What was typed is kept for the form.
    assert.equal(languagesState(ctx).afterRun.draft?.name, "Lint");
    await controller.handle("afterAdd", { kind: "script", name: "Lint", script: "tools/lint.py", args: "--all\n\nmy file.txt\n",
      cwd: "tools", requires: ">=3.12", when: "before" }, ctx);
    assert.deepEqual(JSON.parse(rec.runs[0].args[6]), { name: "Lint", script: "tools/lint.py", args: ["--all", "my file.txt"],
      requires_python: ">=3.12", cwd: "tools", when: "before" });
    assert.equal(languagesState(ctx).afterRun.draft, null);
  });

  it("Choose File keeps a script inside the project, relative, and refuses one outside", async () => {
    const inside = fakeCtx(withScript(), { picked: FOLDER + "\\tools\\gen.py" });
    await controller.handle("afterPickScript", { draft: { kind: "script", name: "Gen" } }, inside.ctx);
    assert.equal(languagesState(inside.ctx).afterRun.draft?.script, "tools/gen.py");
    assert.equal(languagesState(inside.ctx).afterRun.draft?.name, "Gen");
    const outside = fakeCtx(withScript(), { picked: "D:\\elsewhere\\gen.py" });
    await controller.handle("afterPickScript", { draft: { kind: "script", name: "Gen" } }, outside.ctx);
    assert.equal(languagesState(outside.ctx).afterRun.draft?.script, "");
    assert.match(languagesState(outside.ctx).afterRun.result?.line || "", /inside this project's folder/);
  });

  it("Edit fills the form from a step; a renamed step is added and the old name removed", async () => {
    const { ctx, rec } = fakeCtx(withScript());
    await controller.handle("afterEdit", { name: "Check keys" }, ctx);
    const draft = languagesState(ctx).afterRun.draft!;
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
      line: "Not translated: a step before translation did not finish (Finished.). Fix it on Setup > Languages, then translate again." });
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
    const s = screen({ ...languagesState(fakeCtx(withScript({ ok: false, problem: "wrong_version",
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

/** Draw the Languages screen for a state in a fake window. */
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
  const strings = Object.assign({}, ...["kit", "languages", "overview", "translate"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({ type: "init", section: "setup", active: "languages", strings, features: {}, dev: false, folds: {},
    tabs: [{ id: "engines", label: "Engines", count: null }, { id: "languages", label: "Languages", count: null }],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  send({ type: "tab", tab: "languages", version: 1, state });
  const buttons = (label: string): FakeElement[] => root.findAll((e) => e.tagName === "button" && e.textContent === label);
  const primaries = (): FakeElement[] => blueButtons(root);
  // The host's warnings (a failed update, two primaries) land in the fake window's console.
  return { root, posted, buttons, primaries, errors: win.warnings };
}

describe("languages screen", () => {
  const stateFor = (over: Partial<LanguagesState> = {}) => ({ ...languagesState(fakeCtx(results()).ctx), ...over, confirm: null });

  it("draws the headline, the rows and the found text list place, with Translate as the one primary", () => {
    const s = screen(stateFor());
    assert.deepEqual(s.errors, []);
    const text = s.root.textContent;
    assert.ok(text.includes("my_app: translated into 8 languages"), text.slice(0, 200));
    assert.ok(text.includes("German") && text.includes("99% translated"));
    assert.ok(text.includes("lib/l10n") && text.includes("(found automatically)"));
    assert.ok(text.includes("Every change keeps a backup."));
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Translate 48 Texts"]);
    s.primaries()[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "openTranslate", args: null });
  });

  // Owner ruling: no sentence repeated on every row. Both checks: one green icon whose words are its tooltip.
  // A missing check is spelled out as muted text with no warning icon (neutral: no button can add a rule).
  it("a row with both checks shows one green icon; a missing check is muted text, not a warning", () => {
    const base = stateFor();
    const languages = base.languages.map((r) => (r.locale === "de" ? { ...r, checks: { plural: true, ordinal: false } }
      : r.locale === "ja" ? { ...r, checks: null } : r));
    const s = screen({ ...base, languages });
    const row = (locale: string) => s.root.findAll((e) => e.getAttribute("class") === "lang-row" && e.dataset?.locale === locale)[0];
    const fr = row("fr");
    const ok = fr.findAll((e) => (e.getAttribute("class") || "").includes("kit-status"));
    assert.equal(ok.length, 1);
    assert.equal(ok[0].getAttribute("title"), "Plural forms and ordinals (1st, 2nd) are checked");
    assert.ok(!fr.textContent.includes("not checked"));
    const de = row("de");
    assert.ok(de.textContent.includes("Ordinals (1st, 2nd) not checked"));
    assert.equal(de.findAll((e) => (e.getAttribute("class") || "").includes("kit-status")).length, 0);
    assert.equal(de.findAll((e) => (e.getAttribute("class") || "").includes("codicon-warning")).length, 0);
    // No claim either way when the tool did not say.
    const ja = row("ja");
    assert.equal(ja.findAll((e) => (e.getAttribute("class") || "").includes("kit-status")).length, 0);
    assert.ok(!ja.textContent.includes("checked"));
  });

  it("the row's remove button sends removeLanguage; the switch sends its one-click token", () => {
    const s = screen(stateFor({ approvalSwitch: { allowed: true, token: "tok:approval" } }));
    const remove = s.root.findAll((e) => e.tagName === "button" && e.getAttribute("aria-label") === "Remove German")[0];
    remove.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "removeLanguage", args: { locale: "de" } });
    const sw = s.root.findAll((e) => e.getAttribute("role") === "switch" && e.getAttribute("aria-label") === "Changes to this project's files")[0];
    assert.equal(sw.getAttribute("aria-checked"), "true");
    assert.ok(s.root.textContent.includes("Allowed"));
    sw.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "languages", confirmId: "tok:approval" });
  });

  // Regression: an open inline question (online services, a removal) drew its own blue action beside the
  // headline's blue Translate, two primaries on one tab. The bar's action must be the only primary.
  it("while an inline question is open, its action is the one primary and Translate steps down", () => {
    const s = screen({ ...stateFor(), confirm: { id: "c1", text: "Remove German?", action: "Remove" }, confirmFor: "lang:de" });
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Remove"]);
    assert.equal(s.buttons("Translate 48 Texts").length, 1);
  });

  it("with no language yet, Add is the one primary and the list says what to do", () => {
    const s = screen(stateFor({ languages: [], missing: 0 }));
    assert.ok(s.root.textContent.includes("No language is chosen yet."));
    assert.equal(s.primaries().length, 1);
    assert.match(s.primaries()[0].textContent, /^Add /);
  });

  it("background runs are a read-only line: no switch, and no link until the Projects page exists", () => {
    const s = screen(stateFor({ background: { included: true, projectsPage: false }, runSettings: null }));
    assert.ok(s.root.textContent.includes("Background runs: this project is included."));
    assert.ok(s.root.textContent.includes("Set on the tool-wide Projects page."));
    assert.equal(s.buttons("Open Projects").length, 0);
    const linked = screen(stateFor({ background: { included: false, projectsPage: true }, runSettings: null }));
    linked.buttons("Open Projects")[0].click();
    assert.deepEqual(linked.posted[linked.posted.length - 1], { type: "op", tab: "languages", op: "openProjects", args: null });
  });
  it("the Git card has two switches that send gitSetting; push says it needs the automatic commit", () => {
    const s = screen(stateFor({ git: { commitAfterReview: false, pushAfterCommit: false, canSave: true, saveFailed: false } }));
    assert.ok(s.root.textContent.includes("After review, commit the translation files"));
    assert.ok(s.root.textContent.includes("Applies only when the automatic commit above is on."));
    const sw = s.root.findAll((e) => e.getAttribute("role") === "switch" && e.getAttribute("aria-label") === "Push after committing")[0];
    sw.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "gitSetting",
      args: { key: "pushAfterCommit", on: true } });
    const locked = screen(stateFor({ git: { commitAfterReview: true, pushAfterCommit: false, canSave: false, saveFailed: false } }));
    assert.ok(locked.root.textContent.includes("These choices cannot be saved in this window."));
  });

  it("a failed check has its own card with Try Again, and says no list is shown when there is none", () => {
    const error = { line: "The file could not be read." };
    const s = screen({ ...stateFor(), view: "failed", error, languages: [] });
    assert.ok(s.root.textContent.includes("This project could not be checked"));
    assert.ok(s.root.textContent.includes("The file could not be read."));
    assert.ok(!s.root.textContent.includes("no languages chosen"), "no false headline");
    s.buttons("Try Again")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "refresh" });
    assert.ok(screen({ ...stateFor(), view: "failed", error }).root.textContent.includes("from the check before it"));
  });

  it("the default languages line shows Keep This List, which sends keepDefaults; not drawn for the project's own list", () => {
    const s = screen(stateFor({ fromDefaults: true }));
    assert.ok(s.root.textContent.includes("These are your default languages for new projects."));
    s.buttons("Keep This List")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "keepDefaults", args: null });
    assert.equal(screen(stateFor()).buttons("Keep This List").length, 0);
  });

  it("After translation finishes: Allow Step, Run Now by token, the switch and a preset send their own messages", () => {
    const base = languagesState(fakeCtx(withSteps()).ctx);
    const steps = base.afterRun.steps.map((x, i) => (i === 0 ? x : { ...x, enabled: false, changed: true }));
    const s = screen(stateFor({ afterRun: { ...base.afterRun, steps } }));
    assert.deepEqual(s.errors, []);
    assert.ok(s.root.textContent.includes("After translation finishes"));
    assert.ok(s.root.textContent.includes("Changed since it was allowed."));
    s.buttons("Run Now")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "languages", confirmId: "tok:afterRun:run:regen" });
    s.buttons("Allow Step")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "afterAllow", args: { name: "publish" } });
    const sw = s.root.findAll((e) => e.getAttribute("aria-label") === "Run regen automatically after a run")[0];
    sw.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "languages", confirmId: "tok:afterRun:auto:regen" });
    s.buttons("Add Other")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "afterAddPreset", args: { id: "other" } });
    assert.ok(!/languages\.after\./.test(s.root.textContent));
  });

  it("the last automatic run's failed Git step says so with Open Commit; waiting is plain info", () => {
    const base = languagesState(fakeCtx(withSteps()).ctx);
    const failed = screen(stateFor({ afterRun: { ...base.afterRun, auto: { waiting: false,
      last: { at: "2026-12-04T15:00:00Z", outcome: "git_failed", lines: ["hook said no"], runs: [], log: null, logRef: null } } } }));
    assert.ok(failed.root.textContent.includes("the automatic commit failed"));
    failed.buttons("Open Commit")[0].click();
    assert.deepEqual(failed.posted[failed.posted.length - 1], { type: "switchTab", tab: "finish" });
    const waiting = screen(stateFor({ afterRun: { ...base.afterRun, auto: { waiting: true, last: null } } }));
    assert.ok(waiting.root.textContent.includes("wait for the automatic commit after review"));
    // Waiting for the work under way is plain information too, with no Finish to open.
    const put = screen(stateFor({ afterRun: { ...base.afterRun, auto: { waiting: true, forRun: true, last: null } } }));
    assert.ok(put.root.textContent.includes("start when the current work ends"));
    assert.equal(put.buttons("Open Commit").length, 0);
  });

  it("languages in background runs (E3) are ticks in How this project is translated, sent as Overview's choice", () => {
    const runLocales = { id: "E3", label: "Languages in background runs", about: "Which languages.", outcome: null,
      items: [{ locale: "de", name: "German", on: true }] };
    const ps = { title: "T", about: "A", copyHeld: false, regional: null, varieties: null, variants: null, keepKeys: null,
      phrases: null, runLocales };
    const s = screen(stateFor({ projectSettings: ps as unknown as LanguagesState["projectSettings"] }));
    const box = s.root.findAll((e) => e.tagName === "input" && e.getAttribute("type") === "checkbox")[0];
    assert.ok(box, "the E3 tick is drawn");
    box.checked = false;
    box.dispatch("change");
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "projectSetting",
      args: { id: "E3", locale: "de", on: false } });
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

describe("languages: the app's files", () => {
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
    const state = languagesState(ctx);
    assert.deepEqual(state.afterRun.appFiles!.ask, { folder: "public/l10n",
      sets: [{ resource: "app", translation: "lib/l10n" }, { resource: "ext", translation: "ext/l10n" }] });
    const s = screen({ ...state, confirm: null });
    s.buttons("Copy of ext/l10n")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "afterAppFilesSet", args: { resource: "ext" } });
    await controller.handle("afterAppFilesSet", { resource: "ext" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "app-files-link", "ext", "public/l10n/app_{file_tag}.arb", "--json"]);
    assert.equal(languagesState(ctx).afterRun.appFiles!.ask, null);
  });

  it("shows the tool's refusal of the translation folder in the section", async () => {
    const { ctx } = fakeCtx(twoSets(), { picked: path.join(FOLDER, "lib", "l10n", "app_de.arb") });
    const reason = "lib/l10n holds the translation files. Choose the folder that holds the app's own copy.";
    ctx.run = async () => ({ ok: false, code: 1, reason: "exit", log: null, summary: "",
      json: { schema: "app-files.v1", refused: [{ reason_key: "after_run.refused.own_folder", reason }] } }) as RunOutcome;
    await controller.handle("afterAppFilesPick", null, ctx);
    assert.equal(languagesState(ctx).afterRun.result?.line, reason);
  });

  // With the default already selected, picking it again sends no change event: the button is how it is confirmed.
  it("keeps the shown folder of several with one button, only while it is a default", () => {
    const s = screen({ ...languagesState(fakeCtx(twoSets()).ctx), confirm: null });
    s.buttons("Keep This Folder")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "afterAppFiles",
      args: { resource: "app", value: "assets/l10n/app_{file_tag}.arb" } });
    const chosen = twoSets();
    (chosen.app_files!.data as { links: { how: string }[] }).links[0].how = "chosen";
    assert.equal(screen({ ...languagesState(fakeCtx(chosen).ctx), confirm: null }).buttons("Keep This Folder").length, 0);
  });
});
