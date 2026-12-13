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
    assert.deepEqual(SECTION_TABS.setup, ["engines", "languages", "after", "settings", "projects", "benchmark"]);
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

  // Owner: the steps after translation were never found in the last closed card here. They are their own Setup step; this page
  // keeps one line with the count and a navigation link, which sends openAfter and runs nothing itself.
  it("says how many steps run after translating and links to After Translating; drawn only when the list was read", () => {
    const s = screen(stateFor({ afterSteps: { total: 2, auto: 1 } }));
    assert.ok(s.root.textContent.includes("2 steps after translating, 1 run by themselves."));
    s.buttons("Open After Translating")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "openAfter", args: null });
    assert.equal(screen(stateFor({ afterSteps: null })).buttons("Open After Translating").length, 0);
  });

  it("openAfter opens the After Translating tab and redraws", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("openAfter", null, ctx);
    assert.deepEqual(rec.opened, ["after"]);
    assert.equal(rec.refreshes, 1);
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
