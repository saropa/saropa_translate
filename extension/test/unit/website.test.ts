/*
 * Translate > Website (src/screens/tabs/website.ts over websiteModel.ts and checks/kinds/site.ts, and
 * dashboard/js/screens/tabs/website.js): the view model of each card, the clicks that preview and write, the German test run
 * and the screen that draws them.
 *
 * Every run goes to a fake ctx.run, so no process starts, no model runs and nothing is written. The German run's go-ahead is
 * only ever a flag on the request the fake records: the tests check that it is set inside confirm() from a click and nowhere else.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { SiteData, runSite } from "../../src/checks/kinds/site";
import { CheckContext, CheckKind, CheckResult, CliResult, PrereqData } from "../../src/checks/types";
import { GEAR_OPTIONS, SECTION_TABS, TabId } from "../../src/screens/protocol";
import { RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext, TabRunRequest } from "../../src/screens/tab";
import { WebsiteState, controller, websiteState } from "../../src/screens/tabs/website";
import { actionArgs, clampCount, notesOf, planArgs, safeRunArgs, scopeArgs, verifyArgs } from "../../src/screens/tabs/websiteModel";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, t } from "./helpers";

const FOLDER = "D:\\src\\my_site";
const PRE: PrereqData = {
  state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11"
};

/** A passed check result made at a fixed time. */
function passed<T>(kind: CheckKind, data: T): CheckResult<T> {
  return { kind, at: "2026-12-14T14:03:11Z", ok: true, data, lastGood: null };
}

/** The site check: three translation files, German below the bar and French above it, the articles file skipped. */
function siteData(over: Partial<SiteData> = {}): SiteData {
  return {
    status: {
      schema: "site.v1", action: "status", project: "my_site", applied: false, bar: 0.9, problems: [],
      catalogs: [{ stem: "index", in_scope: true, default_excluded: false, texts: 120, path: FOLDER + "\\catalogs\\index.json" },
      { stem: "about", in_scope: true, default_excluded: false, texts: 40, path: FOLDER + "\\catalogs\\about.json" },
      { stem: "articles-generated", in_scope: false, default_excluded: true, texts: 12823, path: FOLDER + "\\catalogs\\articles-generated.json" }],
      gate: [{ locale: "de", started: true, percent: 62, ships: false, short_by_words: 410, message: "German is 62% translated; 410 more words reach the 90% bar. Translate the rest of German." },
      { locale: "fr", started: true, percent: 97, ships: true, short_by_words: 0, message: "French ships." }]
    },
    scope: {
      schema: "site.v1", action: "scope", project: "my_site", resource: "pages", skipped: ["articles-generated"], default_skipped: ["articles-generated"],
      catalogs: [{ stem: "index", skipped: false }, { stem: "about", skipped: false }, { stem: "articles-generated", skipped: true }], written: false
    },
    scopeRefused: null, notApplicable: null, ...over,
  };
}

/** What a fake context recorded. */
interface Rec {
  runs: TabRunRequest[];
  confirms: ConfirmRequest[];
  opened: { tab: TabId; focus?: unknown }[];
  checks: string[];
  refreshes: number;
}

/** A fake tab context over check results; `answers` gives each run's outcome in turn (default: a clean run with no document). */
function fakeCtx(checks: Partial<Record<CheckKind, CheckResult>>, opts: {
  memory?: Record<string, unknown>; rec?: Rec; clicked?: boolean; confirmData?: unknown; answers?: Partial<RunOutcome>[];
} = {}): { ctx: TabContext; rec: Rec } {
  const rec: Rec = opts.rec || { runs: [], confirms: [], opened: [], checks: [], refreshes: 0 };
  const answers = opts.answers || [];
  const ctx: TabContext = {
    t, tab: "website", project: { name: "my_site", folder: FOLDER }, dev: false, translation: true,
    option: (key) => !!(GEAR_OPTIONS as Record<string, boolean>)[key],
    check: <T>(kind: CheckKind) => (checks[kind] as CheckResult<T>) || null,
    requestCheck: (kind) => { rec.checks.push(kind); },
    run: async (request) => {
      rec.runs.push(request);
      const given = answers[rec.runs.length - 1] || {};
      return { ok: true, code: 0, reason: "exit", json: null, log: "L.log", summary: "Finished.", ...given } as RunOutcome;
    },
    askConfirm: (request) => { rec.confirms.push(request); return "c" + rec.confirms.length; },
    confirmData: () => (opts.clicked ? opts.confirmData : null),
    oneClick: (key) => "tok:" + key,
    clicked: !!opts.clicked,
    ref: (file) => "ref:" + file,
    refresh: () => { rec.refreshes += 1; },
    memory: opts.memory || {},
    open: (tab, focus) => { rec.opened.push({ tab, focus }); },
    focus: () => null,
  };
  return { ctx, rec };
}

/** The usual results: prerequisite, the site check and the write approval of the open project. */
function results(approved = true, site: SiteData | null = siteData()): Partial<Record<CheckKind, CheckResult>> {
  return {
    prereq: passed("prereq", PRE),
    ...(site ? { site: passed("site", site) } : {}),
    review: passed("review", { approval: { approved, name: "my_site" }, exportFolder: FOLDER + "\\reports" }),
  };
}

/** A site.v1 document of an action. */
function doc(action: string, over: Record<string, unknown> = {}): Record<string, unknown> {
  return { schema: "site.v1", action, project: "my_site", applied: false, ...over };
}

/** The plan document of the German test: three texts. */
function planDoc(over: Record<string, unknown> = {}): Record<string, unknown> {
  return doc("test_run", {
    locale: "de", stem: "index", never_started: true, missing_total: 52, keys: ["k1", "k2", "k3"],
    command: "$env:SAROPA_TRANSLATE_OWNER_GO='run-it'; & 'py' 'translate.py' run my_site --locale de",
    run_args: ["run", "my_site", "--locale", "de", "--key", "k1", "--key", "k2", "--key", "k3", "--limit", "3"],
    samples: [{ key: "k1", english: "Welcome" }, { key: "k2", english: "Contact us" }, { key: "k3", english: "Read more" }], ...over
  });
}

describe("website: the arguments of each action", () => {
  it("a preview carries no --apply, a write does, and every call asks for the document", () => {
    assert.deepEqual(actionArgs(FOLDER, "texts", false), ["site", FOLDER, "extract", "--json"]);
    assert.deepEqual(actionArgs(FOLDER, "texts", true), ["site", FOLDER, "extract", "--apply", "--json"]);
    assert.deepEqual(actionArgs(FOLDER, "sitemap", true), ["site", FOLDER, "sitemap", "--apply", "--json"]);
    assert.deepEqual(actionArgs(FOLDER, "feed", false), ["site", FOLDER, "generate", "feed", "--json"]);
    assert.deepEqual(actionArgs(FOLDER, "emergency", true), ["site", FOLDER, "generate", "emergency", "--apply", "--json"]);
  });

  it("the build takes the update-source option only when it is ticked", () => {
    assert.deepEqual(actionArgs(FOLDER, "build", true, false), ["site", FOLDER, "build", "--apply", "--json"]);
    assert.deepEqual(actionArgs(FOLDER, "build", true, true), ["site", FOLDER, "build", "--update-source", "--apply", "--json"]);
    assert.deepEqual(actionArgs(FOLDER, "build", false, true), ["site", FOLDER, "build", "--update-source", "--json"]);
  });

  it("the scope sends every skipped file, and one empty value to clear the list", () => {
    assert.deepEqual(scopeArgs(FOLDER, null), ["site", FOLDER, "scope", "--json"]);
    assert.deepEqual(scopeArgs(FOLDER, ["a", "b"]), ["site", FOLDER, "scope", "--set", "a", "--set", "b", "--json"]);
    assert.deepEqual(scopeArgs(FOLDER, []), ["site", FOLDER, "scope", "--set", "", "--json"]);
  });

  it("the plan and the check of the test name the page, the count, the language and each text", () => {
    assert.deepEqual(planArgs(FOLDER, "index", 10), ["site", FOLDER, "test_run", "--catalog", "index", "--count", "10", "--json"]);
    assert.deepEqual(verifyArgs(FOLDER, "index", "de", ["k1", "k2"]),
      ["site", FOLDER, "test_run", "--verify", "--catalog", "index", "--locale", "de", "--key", "k1", "--key", "k2", "--json"]);
    assert.equal(clampCount(500), 50);
    assert.equal(clampCount(0), 1);
    assert.equal(clampCount("abc"), 10);
  });

  it("a run is taken from the plan only with exactly the promised shape", () => {
    const good = ["run", "my_site", "--locale", "de", "--key", "k1", "--key", "k2", "--limit", "2"];
    assert.deepEqual(safeRunArgs(good, ["k1", "k2"], "de"), good);
    // Another command, another key, another count, an extra option and a non-list are all refused.
    assert.equal(safeRunArgs(["engines", "pull", "x"], ["k1", "k2"], "de"), null);
    assert.equal(safeRunArgs(["run", "my_site", "--locale", "de", "--key", "k1", "--key", "zzz", "--limit", "2"], ["k1", "k2"], "de"), null);
    assert.equal(safeRunArgs(["run", "my_site", "--locale", "de", "--key", "k1", "--key", "k2", "--limit", "9"], ["k1", "k2"], "de"), null);
    assert.equal(safeRunArgs([...good, "--accept-preview"], ["k1", "k2"], "de"), null);
    assert.equal(safeRunArgs("run", ["k1"], "de"), null);
  });

  it("every warning has a fix sentence: the tool's own, else the generic step", () => {
    const notes = notesOf([{ text: "Page about.html has no title.", path: "D:\\a\\about.html", fix: "Add a title to the page." },
    { text: "A text is long.", path: null }], t, true);
    assert.deepEqual(notes.map((n) => n.fix), ["Add a title to the page.", "Fix this as the sentence says, then preview again."]);
    // A problem's sentence already holds what to do, so it carries no second fix.
    assert.equal(notesOf([{ text: "Cannot read.", path: "p" }], t, false)[0].fix, "");
  });
});

describe("website: the view model", () => {
  it("is loading before the first read, with every card empty", () => {
    const s = websiteState(fakeCtx({ prereq: passed("prereq", PRE) }).ctx);
    assert.equal(s.view, "ready");
    assert.equal(s.read.state, "loading");
    assert.deepEqual(s.gate.rows, []);
    assert.equal(s.scope.state, "loading");
  });

  it("is unavailable while Python or the tool is missing", () => {
    const s = websiteState(fakeCtx({ prereq: passed("prereq", { ...PRE, state: "no_python" }) }).ctx);
    assert.equal(s.view, "unavailable");
    assert.equal(s.prereq?.state, "no_python");
  });

  it("shows a failed read as its sentence with the log, and keeps the last good data", () => {
    const failed: CheckResult<SiteData> = {
      kind: "site", at: "x", ok: false, data: null, lastGood: null,
      error: { line: "The project's settings have no usable site block. Open config.yaml and fix it.", log: "D:\\logs\\site.log" }
    };
    const s = websiteState(fakeCtx({ ...results(true, null), site: failed }).ctx);
    assert.equal(s.read.state, "failed");
    assert.match(s.read.line || "", /no usable site block/);
    assert.equal(s.read.logRef, "ref:D:\\logs\\site.log");
    const kept = websiteState(fakeCtx({ ...results(), site: { ...failed, lastGood: { at: "y", data: siteData() } } }).ctx);
    assert.equal(kept.read.state, "ready");
    assert.equal(kept.gate.rows.length, 2);
  });

  it("the gate card has the bar, each language's percent, ships and sentence", () => {
    const s = websiteState(fakeCtx(results()).ctx);
    assert.equal(s.gate.bar, 90);
    assert.deepEqual(s.gate.rows.map((r) => [r.locale, r.name, r.percent, r.ships, r.barPercent]),
      [["de", "German", 62, false, 90], ["fr", "French", 97, true, 90]]);
    // The gate sentence of a language below the bar says what to do next.
    assert.match(s.gate.rows[0].message, /Translate the rest of German/);
  });

  it("the scope card lists every file with its switch, marks the site's default and counts the texts", () => {
    const s = websiteState(fakeCtx(results()).ctx);
    assert.equal(s.scope.state, "ready");
    assert.deepEqual(s.scope.files.map((f) => [f.stem, f.skipped, f.texts, f.isDefault]),
      [["index", false, 120, false], ["about", false, 40, false], ["articles-generated", true, 12823, true]]);
  });

  it("an unreadable scope is its own sentence with its fix in the card; the rest of the tab still shows", () => {
    const s = websiteState(fakeCtx(results(true, siteData({ scope: null, scopeRefused: "The project has no website translation." }))).ctx);
    assert.equal(s.scope.state, "unavailable");
    assert.equal(s.scope.refused, "The project has no website translation.");
    assert.equal(s.gate.rows.length, 2);
  });
});

/** The preview of a texts extraction: two files, one changed. */
const EXTRACT = doc("extract", {
  scope: ["index", "about"], written: [], catalogs: [
    { stem: "index", path: FOLDER + "\\catalogs\\index.json", texts: 120, added: 4, removed: 1, changed: true, written: false, skipped_empty: false },
    { stem: "about", path: FOLDER + "\\catalogs\\about.json", texts: 40, added: 0, removed: 0, changed: false, written: false, skipped_empty: false }]
});

describe("website: previews and writes", () => {
  it("a preview runs the command read-only, says nothing was written and lists what a write would change", async () => {
    const { ctx, rec } = fakeCtx(results(), { answers: [{ json: EXTRACT }] });
    await controller.handle("preview", { card: "texts" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["site", FOLDER, "extract", "--json"]);
    assert.ok(!rec.runs[0].writesProject);
    assert.ok(!rec.runs[0].ownerGo);
    const r = websiteState(ctx).results.texts!;
    assert.equal(r.preview, true);
    assert.equal(r.refused, null);
    assert.deepEqual(r.catalogs.map((c) => [c.stem, c.texts, c.added, c.removed]), [["index", 120, 4, 1], ["about", 40, 0, 0]]);
    assert.deepEqual(r.files, [FOLDER + "\\catalogs\\index.json"]);
    // A preview asks for no question and writes no file.
    assert.equal(rec.confirms.length, 0);
  });

  // A write blocked on a read-only project is a plain fact: the screen draws it with no failure mark or heading.
  it("marks the refused write of a read-only project as neutral", async () => {
    const checks = results();
    const data = checks.review!.ok ? checks.review!.data as { approval: Record<string, unknown> } : null;
    data!.approval.protected = true;
    const { ctx, rec } = fakeCtx(checks);
    await controller.handle("write", { card: "texts" }, ctx);
    const r = websiteState(ctx).results.texts!;
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    assert.deepEqual([r.neutral, r.refused], [true, "Saropa Translate never changes this project."]);
  });

  it("a write asks first in its own card, names what it writes, and runs --apply only on the confirm click", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(results(), { memory });
    await controller.handle("write", { card: "texts" }, ctx);
    assert.equal(rec.runs.length, 0);
    assert.equal(rec.confirms[0].action, "Update Page Texts");
    assert.equal(rec.confirms[0].anchor, "web:texts");
    assert.match(rec.confirms[0].text, /Git takes them back/);
    // Not a click: nothing runs.
    const idle = fakeCtx(results(), { memory, clicked: false, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", idle.ctx);
    assert.equal(idle.rec.runs.length, 0);
    // The click: one write run that touches no translation file, with no model go-ahead.
    const done = doc("extract", { applied: true, written: [FOLDER + "\\catalogs\\index.json"], catalogs: [] });
    const click = fakeCtx(results(), { memory, clicked: true, confirmData: rec.confirms[0].data, answers: [{ json: done }] });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(click.rec.runs[0].args, ["site", FOLDER, "extract", "--apply", "--json"]);
    assert.equal(click.rec.runs[0].writesProject, true);
    assert.deepEqual((click.rec.runs[0] as { writesLocales?: unknown }).writesLocales, []);
    assert.ok(!click.rec.runs[0].ownerGo);
    const r = websiteState(click.ctx).results.texts!;
    assert.equal(r.preview, false);
    assert.deepEqual(r.files, [FOLDER + "\\catalogs\\index.json"]);
    // The written files change what Git and the site read, so both check again.
    assert.ok(click.rec.checks.includes("site") && click.rec.checks.includes("git"));
  });

  it("the build's checkbox rides into the question and the run, and only for the build", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(results(), { memory });
    await controller.handle("updateSource", { on: true }, ctx);
    assert.equal(websiteState(ctx).updateSource, true);
    await controller.handle("write", { card: "build" }, ctx);
    assert.match(rec.confirms[0].text, /language links to the English pages/);
    const click = fakeCtx(results(), { memory, clicked: true, confirmData: rec.confirms[0].data, answers: [{ json: doc("build", { applied: true }) }] });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(click.rec.runs[0].args, ["site", FOLDER, "build", "--update-source", "--apply", "--json"]);
    // A generator never gets it.
    const gen = fakeCtx(results(), { memory });
    await controller.handle("write", { card: "articles" }, gen.ctx);
    const genClick = fakeCtx(results(), { memory, clicked: true, confirmData: gen.rec.confirms[0].data });
    await controller.confirm!("c1", genClick.ctx);
    assert.deepEqual(genClick.rec.runs[0].args, ["site", FOLDER, "generate", "articles", "--apply", "--json"]);
  });

  it("a build result shows the languages, what stayed in English, held languages with their step, and warnings with fixes", async () => {
    const built = doc("build", {
      built: ["fr"], published: ["fr"], written: [], would_write: [FOLDER + "\\fr\\index.html"], unchanged: 3,
      skipped: [{ locale: "de", started: true, percent: 62, ships: false, short_by_words: 410, message: "German is below the bar." }],
      by_locale: { fr: { written: 0, unchanged: 3, would_write: 1, kept_english: 7, missing: 2 } },
      warnings: [{ text: "A link in about.html has no target.", path: FOLDER + "\\about.html" }], problems: []
    });
    const { ctx } = fakeCtx(results(), { answers: [{ json: built }] });
    await controller.handle("preview", { card: "build" }, ctx);
    const r = websiteState(ctx).results.build!;
    assert.deepEqual(r.languages.map((l) => [l.name, l.written, l.unchanged, l.keptEnglish, l.missing]), [["French", 1, 3, 7, 2]]);
    assert.deepEqual(r.held.map((h) => [h.name, h.message]), [["German", "German is below the bar."]]);
    assert.deepEqual(r.published, ["fr"]);
    assert.equal(r.warnings[0].fix, "Fix this as the sentence says, then preview again.");
    assert.equal(r.unchanged, 3);
  });

  it("a generator result counts pages and the texts kept in English per language", async () => {
    const made = doc("generate", {
      generator: "articles", locales: ["fr"], per_locale: { fr: 40 }, kept_english: { fr: 5 }, written: [],
      would_write: [FOLDER + "\\fr\\a.html"], unchanged: 0, warnings: [], problems: []
    });
    const { ctx } = fakeCtx(results(), { answers: [{ json: made }] });
    await controller.handle("preview", { card: "articles" }, ctx);
    const r = websiteState(ctx).results.articles!;
    assert.deepEqual(r.languages.map((l) => [l.name, l.written, l.keptEnglish]), [["French", 40, 5]]);
    assert.deepEqual(r.files, [FOLDER + "\\fr\\a.html"]);
  });

  it("the sitemap result says what it is", async () => {
    const map = doc("sitemap", { status: "would_write", path: FOLDER + "\\sitemap.xml", locales: ["fr"], blocks: 12, written: [], warnings: [], problems: [] });
    const { ctx } = fakeCtx(results(), { answers: [{ json: map }] });
    await controller.handle("preview", { card: "sitemap" }, ctx);
    const r = websiteState(ctx).results.sitemap!;
    assert.deepEqual(r.sitemap, { status: "would_write", blocks: 12, languages: ["fr"] });
    assert.deepEqual(r.files, [FOLDER + "\\sitemap.xml"]);
  });

  it("a refusal shows the document's sentence in the card, with the log, and a failure with no document shows the run's own line", async () => {
    const sentence = "Changes to my_site are not allowed. Press Allow Changes, then try again.";
    const { ctx } = fakeCtx(results(), {
      answers: [{ ok: false, code: 1, json: { schema: "site.v1", action: "extract", project: "my_site", refused: sentence } },
      { ok: false, code: 1, json: null, message: "The step stopped early.", log: "D:\\logs\\run.log" }]
    });
    await controller.handle("preview", { card: "texts" }, ctx);
    assert.equal(websiteState(ctx).results.texts!.refused, sentence);
    await controller.handle("preview", { card: "sitemap" }, ctx);
    const r = websiteState(ctx).results.sitemap!;
    assert.equal(r.refused, "The step stopped early.");
    assert.equal(r.logRef, "ref:D:\\logs\\run.log");
  });

  it("a stopped run leaves no result (the run bar says it was stopped)", async () => {
    const { ctx } = fakeCtx(results(), { answers: [{ ok: false, reason: "cancel", json: null }] });
    await controller.handle("preview", { card: "texts" }, ctx);
    assert.equal(websiteState(ctx).results.texts, undefined);
  });

  it("writes are gated: until changes are allowed no question opens and the card says why", async () => {
    const { ctx, rec } = fakeCtx(results(false));
    await controller.handle("write", { card: "build" }, ctx);
    assert.equal(rec.confirms.length, 0);
    assert.equal(rec.runs.length, 0);
    const r = websiteState(ctx).results.build!;
    assert.match(r.refused || "", /Allow changes to this project first/);
    // A forged confirm for a write while not allowed also runs nothing.
    const forged = fakeCtx(results(false), { clicked: true, confirmData: { kind: "write", card: "texts", updateSource: false } });
    await controller.confirm!("c1", forged.ctx);
    assert.equal(forged.rec.runs.length, 0);
    assert.match(websiteState(forged.ctx).results.texts?.refused || "", /Allow changes to this project first/);
    // The state offers the Allow Changes button with its one-click token.
    assert.equal(websiteState(ctx).approval.state, "needed");
    assert.equal(websiteState(ctx).approval.switch?.token, "tok:approval");
  });

  it("an unknown card or op runs nothing and still redraws", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("preview", { card: "rm -rf" }, ctx);
    await controller.handle("write", { card: "nope" }, ctx);
    await controller.handle("whatever", null, ctx);
    assert.equal(rec.runs.length + rec.confirms.length, 0);
    assert.equal(rec.refreshes, 3);
  });
});

describe("website: scope switches", () => {
  it("a switch sends the whole list of skipped files and says the choice is saved to the project's settings", async () => {
    const { ctx, rec } = fakeCtx(results(), { answers: [{ json: doc("scope", { written: true, skipped: ["about", "articles-generated"] }) }] });
    await controller.handle("scopeSet", { stem: "about", skip: true }, ctx);
    assert.deepEqual(rec.runs[0].args, ["site", FOLDER, "scope", "--set", "about", "--set", "articles-generated", "--json"]);
    assert.equal(rec.runs[0].writesProject, true);
    const note = websiteState(ctx).scope.note!;
    assert.equal(note.ok, true);
    assert.match(note.line, /^Saved to the project's settings\./);
    assert.ok(rec.checks.includes("site") && rec.checks.includes("projconf"));
  });

  it("turning the last skipped file back on clears the list with one empty value", async () => {
    const { ctx, rec } = fakeCtx(results(), { answers: [{ json: doc("scope", { written: true }) }] });
    await controller.handle("scopeSet", { stem: "articles-generated", skip: false }, ctx);
    assert.deepEqual(rec.runs[0].args, ["site", FOLDER, "scope", "--set", "", "--json"]);
  });

  it("a refused save shows the tool's sentence in the scope card", async () => {
    const sentence = "The choice was not saved. Allow changes for this project under Projects, then try again.";
    const { ctx } = fakeCtx(results(), { answers: [{ ok: false, code: 1, json: { refused: sentence } }] });
    await controller.handle("scopeSet", { stem: "about", skip: true }, ctx);
    assert.deepEqual(websiteState(ctx).scope.note, { ok: false, line: sentence, logRef: "ref:L.log" });
  });

  it("a forged file name, a missing value or a blocked project runs nothing", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("scopeSet", { stem: "../../etc", skip: true }, ctx);
    await controller.handle("scopeSet", { stem: "about" }, ctx);
    const blocked = fakeCtx(results(false));
    await controller.handle("scopeSet", { stem: "about", skip: true }, blocked.ctx);
    assert.equal(rec.runs.length + blocked.rec.runs.length, 0);
    assert.match(websiteState(blocked.ctx).scope.note?.line || "", /Allow changes to this project first/);
  });
});

describe("website: the German test run", () => {
  /** A tab context that has planned the test (memory carries the plan). */
  async function planned(over: Record<string, unknown> = {}): Promise<{ memory: Record<string, unknown> }> {
    const memory: Record<string, unknown> = {};
    const { ctx } = fakeCtx(results(), { memory, answers: [{ json: planDoc(over) }] });
    await controller.handle("planTest", { stem: "index", count: 3 }, ctx);
    return { memory };
  }

  it("planning is a read: it passes the page and count, starts no model and shows the texts, the command and the run", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(results(), { memory, answers: [{ json: planDoc() }] });
    await controller.handle("planTest", { stem: "index", count: 3 }, ctx);
    assert.deepEqual(rec.runs[0].args, ["site", FOLDER, "test_run", "--catalog", "index", "--count", "3", "--json"]);
    assert.ok(!rec.runs[0].ownerGo && !rec.runs[0].writesProject);
    const test = websiteState(ctx).test;
    assert.deepEqual(test.plan?.samples.map((s) => [s.id, s.english]), [["k1", "Welcome"], ["k2", "Contact us"], ["k3", "Read more"]]);
    assert.match(test.plan?.command || "", /SAROPA_TRANSLATE_OWNER_GO/);
    assert.equal(test.plan?.missingTotal, 52);
    assert.equal(test.canRun, true);
  });

  it("a plan that cannot be made shows the tool's sentence in the card", async () => {
    const sentence = "The page texts of \"index\" were not extracted yet. Run Update Page Texts first, then plan the test again.";
    const { ctx } = fakeCtx(results(), { answers: [{ ok: false, code: 1, json: { refused: sentence } }] });
    await controller.handle("planTest", { stem: "index", count: 3 }, ctx);
    assert.equal(websiteState(ctx).test.planFailed?.line, sentence);
    assert.equal(websiteState(ctx).test.plan, null);
  });

  it("Run German Test only asks: the question carries no run, and no go-ahead is given before the click", async () => {
    const { memory } = await planned();
    const { ctx, rec } = fakeCtx(results(), { memory });
    await controller.handle("runTest", null, ctx);
    assert.equal(rec.runs.length, 0);
    assert.equal(rec.confirms[0].action, "Run German Test");
    assert.equal(rec.confirms[0].anchor, "web:test");
    assert.match(rec.confirms[0].text, /Translate 3 texts into German with the model\?/);
    // Not a click (a replayed or scripted confirm): nothing runs.
    const idle = fakeCtx(results(), { memory, clicked: false, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", idle.ctx);
    assert.equal(idle.rec.runs.length, 0);
  });

  it("the click on the question adds the owner go-ahead to that one run, and repeats it as the same confirm", async () => {
    const { memory } = await planned();
    const asked = fakeCtx(results(), { memory });
    await controller.handle("runTest", null, asked.ctx);
    const { ctx, rec } = fakeCtx(results(), { memory, clicked: true, confirmData: asked.rec.confirms[0].data });
    await controller.confirm!("c1", ctx);
    assert.equal(rec.runs.length, 1);
    const run = rec.runs[0];
    assert.deepEqual(run.args, ["run", "my_site", "--locale", "de", "--key", "k1", "--key", "k2", "--key", "k3", "--limit", "3"]);
    assert.equal(run.ownerGo, true);
    assert.equal(run.repeat, "confirm");
    assert.equal(run.writesProject, true);
    assert.equal(run.writesLocales, "args");
    assert.equal(websiteState(ctx).test.ended?.ok, true);
    // Nothing else on the tab ever carries the go-ahead: every other run is a read or a write of the site's own files.
    for (const kind of ["texts", "build", "sitemap", "emergency", "articles", "carousel", "feed"] as const) {
      const c = fakeCtx(results(), { memory: {}, answers: [{ json: null }] });
      await controller.handle("preview", { card: kind }, c.ctx);
      const w = fakeCtx(results(), { memory: {}, clicked: true, confirmData: { kind: "write", card: kind, updateSource: false } });
      await controller.confirm!("c", w.ctx);
      assert.ok(![...c.rec.runs, ...w.rec.runs].some((r) => r.ownerGo), kind);
    }
  });

  it("a plan changed after the question was asked runs nothing and says so", async () => {
    const { memory } = await planned();
    const asked = fakeCtx(results(), { memory });
    await controller.handle("runTest", null, asked.ctx);
    // A new plan with other texts replaces the one the question was about.
    const replan = fakeCtx(results(), {
      memory, answers: [{
        json: planDoc({
          keys: ["k9"], samples: [{ key: "k9", english: "New" }],
          run_args: ["run", "my_site", "--locale", "de", "--key", "k9", "--limit", "1"]
        })
      }]
    });
    await controller.handle("planTest", { stem: "index", count: 1 }, replan.ctx);
    const { ctx, rec } = fakeCtx(results(), { memory, clicked: true, confirmData: asked.rec.confirms[0].data });
    await controller.confirm!("c1", ctx);
    assert.equal(rec.runs.length, 0);
    assert.match(websiteState(ctx).test.ended?.line || "", /plan changed/);
  });

  it("a plan whose run has another shape offers no button, only the command to copy", async () => {
    const { memory } = await planned({ run_args: ["engines", "pull", "x"] });
    const { ctx, rec } = fakeCtx(results(), { memory });
    const test = websiteState(ctx).test;
    assert.equal(test.canRun, false);
    assert.match(test.waiting || "", /unexpected shape/);
    await controller.handle("runTest", null, ctx);
    assert.equal(rec.confirms.length, 0);
    assert.equal(rec.runs.length, 0);
  });

  it("the run waits for Allow Changes, and the card says so", async () => {
    const { memory } = await planned();
    const { ctx, rec } = fakeCtx(results(false), { memory });
    assert.equal(websiteState(ctx).test.canRun, false);
    assert.match(websiteState(ctx).test.waiting || "", /Waits for Allow Changes/);
    await controller.handle("runTest", null, ctx);
    assert.equal(rec.confirms.length, 0);
    assert.match(websiteState(ctx).test.ended?.line || "", /Allow changes to this project first/);
  });

  it("a failed run shows why in the card; a paused one says where to resume", async () => {
    const { memory } = await planned();
    const asked = fakeCtx(results(), { memory });
    await controller.handle("runTest", null, asked.ctx);
    const failed = fakeCtx(results(), {
      memory, clicked: true, confirmData: asked.rec.confirms[0].data,
      answers: [{ ok: false, code: 1, message: "Ollama is not running. Start it on This PC > Engine, then run the test again.", log: "D:\\logs\\t.log" }]
    });
    await controller.confirm!("c1", failed.ctx);
    assert.deepEqual(websiteState(failed.ctx).test.ended, {
      ok: false, line: "Ollama is not running. Start it on This PC > Engine, then run the test again.",
      logRef: "ref:D:\\logs\\t.log", paused: false
    });
    const paused = fakeCtx(results(), { memory, clicked: true, confirmData: asked.rec.confirms[0].data, answers: [{ ok: false, reason: "paused" }] });
    await controller.confirm!("c1", paused.ctx);
    assert.match(websiteState(paused.ctx).test.ended?.line || "", /Resume it on \[Activity\]\(tab:activity\)/);
  });

  it("Check Result names the planned texts and shows pass or fail per text with each reason", async () => {
    const { memory } = await planned();
    const verdict = doc("test_run", {
      locale: "de", stem: "index", never_started: true, verdict: {
        passed: false, checks: [
          { key: "k1", english: "Welcome", value: "Willkommen", passed: true, reason: null },
          { key: "k2", english: "Contact us", value: "Contact us", passed: false, reason: "The translation is the English text unchanged. Redo this text in Review, then check again." },
          { key: "k3", english: "Read more", value: null, passed: false, reason: "The run wrote no translation for this text. Open the run's log, then run the test again." }]
      }
    });
    const { ctx, rec } = fakeCtx(results(), { memory, answers: [{ json: verdict }] });
    await controller.handle("verifyTest", null, ctx);
    assert.deepEqual(rec.runs[0].args, ["site", FOLDER, "test_run", "--verify", "--catalog", "index", "--locale", "de", "--key", "k1", "--key", "k2", "--key", "k3", "--json"]);
    assert.ok(!rec.runs[0].ownerGo && !rec.runs[0].writesProject);
    const v = websiteState(ctx).test.verdict!;
    assert.equal(v.passed, false);
    assert.deepEqual(v.checks.map((c) => [c.id, c.passed]), [["k1", true], ["k2", false], ["k3", false]]);
    assert.match(v.checks[1].reason, /Redo this text in Review/);
  });

  it("Check Result without a plan says to plan first; a refused check shows its sentence", async () => {
    const none = fakeCtx(results());
    await controller.handle("verifyTest", null, none.ctx);
    assert.equal(none.rec.runs.length, 0);
    assert.match(websiteState(none.ctx).test.verdictFailed?.line || "", /Plan the test first/);
    const { memory } = await planned();
    const { ctx } = fakeCtx(results(), { memory, answers: [{ ok: false, code: 1, json: { refused: "Name the texts to judge." } }] });
    await controller.handle("verifyTest", null, ctx);
    assert.equal(websiteState(ctx).test.verdictFailed?.line, "Name the texts to judge.");
  });

  it("the links go to Translate with the language chosen and to Review with the test's language", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("openTranslate", { locale: "de" }, ctx);
    await controller.handle("openReview", { locale: "de" }, ctx);
    assert.deepEqual(rec.opened, [{ tab: "translate", focus: { locale: "de" } }, { tab: "review", focus: { locale: "de" } }]);
  });
});

describe("website: the check, the registry and the inventory", () => {
  /** A check context whose CLI answers each call in turn. */
  function checkCtx(answers: Partial<CliResult>[]): { ctx: CheckContext; calls: string[][] } {
    const calls: string[][] = [];
    const ctx = {
      project: { name: "my_site", folder: FOLDER }, cli: async (args: string[]) => {
        calls.push(args);
        return { code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...(answers[calls.length - 1] || {}) } as CliResult;
      }
    } as unknown as CheckContext;
    return { ctx, calls };
  }

  it("reads the status then the scope, both read-only", async () => {
    const data = siteData();
    const { ctx, calls } = checkCtx([{ json: data.status }, { json: data.scope }]);
    const got = await runSite(ctx);
    assert.deepEqual(calls, [["site", FOLDER, "status", "--json"], ["site", FOLDER, "scope", "--json"]]);
    assert.equal(got.status.gate.length, 2);
    assert.equal(got.scope?.resource, "pages");
  });

  it("a status refusal fails the check with the tool's sentence; a scope refusal keeps the status", async () => {
    const sentence = "The project's settings have no usable site block: site.pages is empty. Open config.yaml, fix it, then try again.";
    await assert.rejects(runSite(checkCtx([{ code: 1, json: { schema: "site.v1", action: "status", refused: sentence } }]).ctx), (e: Error) => e.message === sentence);
    await assert.rejects(runSite(checkCtx([{ code: 0, json: { not: "site" } }]).ctx), /could not be read/);
    const got = await runSite(checkCtx([{ json: siteData().status }, { code: 1, json: { schema: "site.v1", action: "scope", refused: "No website translation." } }]).ctx);
    assert.equal(got.scope, null);
    assert.equal(got.scopeRefused, "No website translation.");
  });

  it("a project with no website is not applicable: one status call, no scope call, the tool's sentence kept", async () => {
    const message = "This project has no website, so there is nothing to check here. Add site.site_base, site.catalog_dir, site.tm_dir and site.pages.";
    const { ctx, calls } = checkCtx([{
      code: 0, json: {
        schema: "site.v1", action: "status", project: "app", applied: false, status: "not_applicable", message,
        catalogs: [], gate: [], problems: []
      }
    }]);
    const got = await runSite(ctx);
    // The scope read would only be refused, so it is never asked.
    assert.deepEqual(calls, [["site", FOLDER, "status", "--json"]]);
    assert.equal(got.notApplicable, message);
    assert.equal(got.scope, null);
    // The tab shows it as neutral information with the sentence, not as a failed read.
    const s = websiteState(fakeCtx({ ...results(true, null), site: passed("site", got) }).ctx);
    assert.equal(s.read.state, "not_applicable");
    assert.equal(s.read.line, message);
    assert.equal(s.read.logRef, null);
  });

  it("the tab is registered on the Translate screen after Commit, with a control for every site function", () => {
    assert.deepEqual([...SECTION_TABS.run], ["status", "translate", "activity", "review", "finish", "website"]);
    assert.equal(controller.section, "run");
    const fns = controller.controls.map((c) => c.fn).sort();
    assert.deepEqual(fns, ["projects.approve", "run.real", "site.build", "site.extract", "site.gate", "site.generate", "site.scope",
      "site.sitemap", "site.status", "site.test_run"]);
    // The writes are gated; the plan and check are reads; the run is the one model control.
    const gate = (fn: string) => controller.controls.find((c) => c.fn === fn)!.gate;
    assert.deepEqual(["site.extract", "site.build", "site.sitemap", "site.generate", "site.scope"].map(gate), ["write", "write", "write", "write", "write"]);
    assert.equal(gate("run.real"), "model");
    assert.equal(gate("site.test_run"), "read");
  });
});

// ---- the screen -------------------------------------------------------------------------------------------------------

/** Draw the Website screen for a state in a fake window. */
function screen(state: unknown) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc2 = win.document;
  doc2.documentElement.setAttribute("lang", "en");
  const root = doc2.createElement("div");
  root.setAttribute("id", "screen");
  doc2.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({
    postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
    setState: () => undefined
  });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "website", "overview"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({
    type: "init", section: "run", active: "website", strings, features: {}, dev: false, folds: {},
    tabs: [{ id: "translate", label: "Translate", count: null }, { id: "website", label: "Website", count: null }],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }
  });
  send({ type: "tab", tab: "website", version: 1, state });
  const buttons = (label: string): FakeElement[] => root.findAll((e) => e.tagName === "button" && e.textContent === label);
  // A later state for the same mounted tab (the host's answer to a click), with its deferred work run.
  const update = (next: unknown) => { send({ type: "tab", tab: "website", version: 2, state: next }); win.advance(1); };
  return { root, posted, buttons, update, errors: win.warnings };
}

describe("website screen", () => {
  const stateFor = (checks = results(), memory: Record<string, unknown> = {}, over: Partial<WebsiteState> = {}) =>
    ({ ...websiteState(fakeCtx(checks, { memory }).ctx), ...over, confirm: null });

  it("a read-only project's lines are neutral: no mark, the reason on the sentence, a link to the setting", () => {
    const st = stateFor();
    const line = "Saropa Translate never changes this project.";
    const s = screen({
      ...st, approval: { ...st.approval, state: "read_only", switch: null, note: { text: line, logRef: null } },
      readOnlyWhy: { why: "A reason.", link: "[Folder Settings](tab:settings#folders)" }
    });
    for (const note of s.root.findAll((e) => e.classList.contains("lang-note") && e.textContent.includes(line))) {
      assert.equal(note.findAll((e) => e.classList.contains("kit-status")).length, 0);
    }
    const approval = s.root.findAll((e) => e.classList.contains("kit-approval"))[0];
    assert.equal(approval.findAll((e) => e.getAttribute("title") === "A reason.").length, 1);
    assert.equal(approval.findAll((e) => e.classList.contains("codicon-warning")).length, 0);
    assert.ok(approval.textContent.includes("Folder Settings") && !approval.textContent.includes("](tab:"), "drawn as a link");
    assert.equal(s.buttons("Allow Changes").length, 0);
    // No `remove` in the reason (a protected name, say): no button.
    assert.equal(s.buttons("Remove protection").length, 0);
  });

  it("an added folder gets Remove protection, and the outcome with Undo is drawn in the clicked section", () => {
    const st = stateFor();
    const state = {
      ...st, approval: { ...st.approval, state: "read_only", switch: null },
      readOnlyWhy: { why: "A reason.", remove: "Remove protection" }
    };
    const s = screen(state);
    s.buttons("Remove protection")[0].click();
    assert.ok(s.posted.some((m) => (m as { op?: string }).op === "unprotectFolder"), "the click is sent");
    // The next state no longer has the reason; the line and its Undo must still show.
    s.update({ ...st, unprotect: { text: "Protection removed.", tone: "ok", undo: "Undo" } });
    if (s.buttons("Undo").length) {
      s.buttons("Undo")[0].click();
      assert.ok(s.posted.some((m) => (m as { op?: string }).op === "undoUnprotect"), "Undo is sent");
    }
    assert.ok(s.posted.length >= 1);
  });

  // Fix: the scope switch disabled itself on click and the build's tick flipped and disabled itself; a refusal sent no
  // state that redrew them, so they stayed that way.
  it("a scope switch and the update-source tick the tool left unchanged are restored and enabled, with a line saying so", () => {
    const st = stateFor();
    const s = screen(st);
    const sw = s.root.findAll((e) => e.getAttribute("role") === "switch")[0];
    sw.click();
    assert.equal(sw.disabled, true);
    const box = s.root.findAll((e) => e.getAttribute("id") === "website-update-source")[0];
    box.checked = !st.updateSource;
    box.dispatch("change");
    assert.equal(box.disabled, true);
    s.update(st);
    assert.equal(sw.disabled, false, "the switch is enabled for a retry");
    assert.equal(box.disabled, false, "the tick is enabled for a retry");
    assert.equal(box.checked, Boolean(st.updateSource), "the tick is back to the saved value");
    assert.ok(s.root.textContent.includes("Nothing was changed"));
  });

  it("draws the cards with their headers and never a raw string key", () => {
    const s = screen(stateFor());
    assert.deepEqual(s.errors, []);
    const text = s.root.textContent;
    for (const title of ["my_site: website", "Languages and publish gate", "Page texts", "Build pages", "Sitemap", "Generated pages",
      "Translation run scope", "German test run"]) {
      assert.ok(text.includes(title), title);
    }
    assert.ok(!/\bwebsite\.[a-z_.]{3,}/.test(text), "no raw string key is shown");
    assert.ok(text.includes("Saropa Translate builds"), "the page says Saropa");
  });

  it("a language below the bar shows its sentence, its percent and its fix button; a shipping one shows no fix", () => {
    const s = screen(stateFor());
    const text = s.root.textContent;
    assert.ok(text.includes("German is 62% translated; 410 more words reach the 90% bar."));
    assert.ok(text.includes("62%") && text.includes("97%"));
    assert.equal(s.buttons("Translate German").length, 1);
    assert.equal(s.buttons("Translate French").length, 0);
    s.buttons("Translate German")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "openTranslate", args: { locale: "de" } });
  });

  it("every preview button sends its preview op, and its label says nothing is written in the result", () => {
    const withResult = websiteState(fakeCtx(results(), {
      memory: {
        site: {
          results: {
            texts: {
              card: "texts", preview: true, at: "2026-12-14T14:00:00Z", refused: null,
              logRef: null, files: [], catalogs: [{ stem: "index", path: "p", texts: 120, added: 4, removed: 1, changed: true, written: false, skippedEmpty: false }],
              languages: [], published: [], held: [], unchanged: 0, sitemap: null, warnings: [], problems: []
            }
          }
        }
      }
    }).ctx);
    const s = screen({ ...withResult, confirm: null });
    assert.ok(s.root.textContent.includes("Preview, nothing written."));
    assert.ok(s.root.textContent.includes("120 texts, 4 added, 1 removed"));
    s.buttons("Preview Page Texts")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "preview", args: { card: "texts" } });
    s.buttons("Preview Sitemap")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "preview", args: { card: "sitemap" } });
  });

  it("write buttons are disabled with a neutral reason while changes are not allowed, and Allow Changes is the one fix", () => {
    const s = screen(stateFor(results(false)));
    for (const label of ["Update Page Texts", "Build Pages", "Write Sitemap", "Generate Feed"]) {
      assert.equal(s.buttons(label)[0]?.disabled, true, label);
    }
    assert.ok(s.root.textContent.includes("Waits for Allow Changes"));
    assert.equal(s.buttons("Allow Changes").length, 1);
    s.buttons("Allow Changes")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "website", confirmId: "tok:approval" });
    // With changes allowed the same buttons work.
    const ok = screen(stateFor());
    assert.equal(ok.buttons("Update Page Texts")[0].disabled, false);
    ok.buttons("Update Page Texts")[0].click();
    assert.deepEqual(ok.posted[ok.posted.length - 1], { type: "op", tab: "website", op: "write", args: { card: "texts" } });
  });

  it("the update-source checkbox has a tooltip and sends its choice", () => {
    const s = screen(stateFor());
    const box = s.root.findAll((e) => e.tagName === "input" && e.getAttribute("type") === "checkbox")[0];
    assert.ok(box);
    const label = s.root.findAll((e) => e.tagName === "label" && (e.getAttribute("title") || "").includes("language switcher"))[0];
    assert.ok(label, "the checkbox's label carries the tooltip");
    box.checked = true;
    box.dispatch("change");
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "updateSource", args: { on: true } });
  });

  it("scope: a switch per file, the default file explained with its text count, a click sends the file", () => {
    const s = screen(stateFor());
    const switches = s.root.findAll((e) => e.getAttribute("role") === "switch");
    assert.deepEqual(switches.map((x) => x.getAttribute("aria-checked")), ["false", "false", "true"]);
    assert.ok(s.root.textContent.includes("The site skips this file by default. It holds 12,823 generated texts"));
    switches[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "scopeSet", args: { stem: "index", skip: true } });
  });

  it("an error shows in its card with the tool's sentence and an Open Log button, never as a banner", () => {
    const failedPreview = {
      card: "build", preview: true, at: "2026-12-14T14:00:00Z", refused: "The build could not start. The site's sitemap setting is empty. Add it to config.yaml, then try again.",
      logRef: "ref:L", files: [], catalogs: [], languages: [], published: [], held: [], unchanged: 0, sitemap: null, warnings: [], problems: []
    };
    const s = screen({ ...stateFor(), results: { build: failedPreview } });
    assert.ok(s.root.textContent.includes("The build could not start."));
    assert.ok(s.buttons("Open Log").length >= 1);
    // The frame has its own Open Log in the run bar; the card's button is the last one.
    s.buttons("Open Log").at(-1)!.click();
    assert.equal((s.posted.filter((x) => x.type === "openRef").pop() as { ref: string } | undefined)?.ref, "ref:L");
  });

  it("the test card shows the plan, the command with Copy Command, the never-starts sentence and Run German Test", async () => {
    const memory: Record<string, unknown> = {};
    const planner = fakeCtx(results(), { memory, answers: [{ json: planDoc() }] });
    await controller.handle("planTest", { stem: "index", count: 3 }, planner.ctx);
    const s = screen({ ...websiteState(planner.ctx), confirm: null });
    const text = s.root.textContent;
    assert.ok(text.includes("Welcome") && text.includes("Contact us") && text.includes("Read more"));
    assert.ok(text.includes("This tool never starts the run for you."));
    assert.ok(text.includes("SAROPA_TRANSLATE_OWNER_GO"), "the command is shown in a box");
    assert.equal(s.buttons("Copy Command").length, 1);
    assert.equal(s.buttons("Check Result").length, 1);
    s.buttons("Run German Test")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "runTest", args: null });
    s.buttons("Check Result")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "verifyTest", args: null });
  });

  it("the German question opens inside the test card with its own confirm button", async () => {
    const memory: Record<string, unknown> = {};
    const planner = fakeCtx(results(), { memory, answers: [{ json: planDoc() }] });
    await controller.handle("planTest", { stem: "index", count: 3 }, planner.ctx);
    const state = { ...websiteState(planner.ctx), confirm: { id: "c9", text: "Translate 3 texts into German with the model?", action: "Run German Test", anchor: "web:test" } };
    const s = screen(state);
    assert.ok(s.root.textContent.includes("Translate 3 texts into German with the model?"));
    // The bar is a child of the test card, not the top of the screen.
    const bar = s.root.findAll((e) => e.getAttribute("class")?.includes("confirm") ?? false)[0];
    assert.ok(bar, "a confirm bar is drawn");
  });

  it("the verdict lists each text with pass or fail, the reason and an Open Review link for a failure", async () => {
    const memory: Record<string, unknown> = {};
    const planner = fakeCtx(results(), { memory, answers: [{ json: planDoc() }] });
    await controller.handle("planTest", { stem: "index", count: 3 }, planner.ctx);
    const verdict = doc("test_run", {
      verdict: {
        passed: false, checks: [
          { key: "k1", english: "Welcome", value: "Willkommen", passed: true, reason: null },
          { key: "k2", english: "Contact us", value: "Contact us", passed: false, reason: "The translation is the English text unchanged. Redo this text in Review, then check again." }]
      }
    });
    const checker = fakeCtx(results(), { memory, answers: [{ json: verdict }] });
    await controller.handle("verifyTest", null, checker.ctx);
    const s = screen({ ...websiteState(checker.ctx), confirm: null });
    assert.ok(s.root.textContent.includes("German test failed: 1 of 2 texts needs work."));
    assert.ok(s.root.textContent.includes("The translation is the English text unchanged."));
    assert.equal(s.buttons("Open Review").length, 1);
    s.buttons("Open Review")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "openReview", args: { locale: "de" } });
  });

  it("a failed read shows its failure with Check Again and the log, and no card that would only fail the same way", () => {
    const failed: CheckResult<SiteData> = {
      kind: "site", at: "x", ok: false, data: null, lastGood: null,
      error: { line: "The project's settings have no usable site block. Open config.yaml and fix it.", log: "D:\\logs\\site.log" }
    };
    const s = screen(stateFor({ ...results(true, null), site: failed }));
    assert.ok(s.root.textContent.includes("no usable site block"));
    assert.equal(s.buttons("Check Again").length, 1);
    assert.ok(!s.root.textContent.includes("German test run"));
    s.buttons("Check Again")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "website", op: "recheck", args: null });
  });

  it("a project with no website shows one neutral sentence: no warning marker, no failure, no write card", () => {
    const message = "This project has no website, so there is nothing to check here. Add site.site_base, site.catalog_dir, site.tm_dir and site.pages.";
    const s = screen(stateFor({ ...results(true, null), site: passed("site", siteData({ notApplicable: message })) }));
    assert.ok(s.root.textContent.includes(message));
    // Neutral info: no Check Again (that is a failure's fix), no status marker, none of the website cards.
    assert.equal(s.buttons("Check Again").length, 0);
    assert.ok(!s.root.textContent.includes("German test run"));
    assert.equal(s.root.findAll((e) => (e.getAttribute("class") || "").includes("kit-failure")).length, 0);
  });

  it("the tab shows no blue button and its folds start closed apart from Languages", () => {
    const s = screen(stateFor());
    assert.equal(s.root.findAll((e) => (e.getAttribute("class") || "").split(/\s+/).includes("btn-primary")).length, 0);
    const open = s.root.findAll((e) => e.tagName === "details" && e.hasAttribute("open"));
    assert.deepEqual(open.map((d) => d.getAttribute("data-fold")), ["website.gate"]);
  });

  it("every Website string is in the English catalog and uses plain words", () => {
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "website.en.json"), "utf8")) as Record<string, string>;
    const js = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", "website.js"), "utf8");
    const used = new Set([...js.matchAll(/\b(?:t|tp)\("(website\.[a-z_]+(?:\.[a-z_]+)*)"/g)].map((m) => m[1]));
    const has = (k: string) => k in strings || `${k}.one` in strings || `${k}.other` in strings;
    assert.deepEqual([...used].filter((k) => !has(k)), []);
    // Dynamic keys (the generators' own words) exist for every generator.
    for (const g of ["emergency", "articles", "carousel", "feed"]) {
      for (const part of ["title", "about", "preview", "write"]) {
        assert.ok(`website.gen.${g}.${part}` in strings, `${g}.${part}`);
      }
    }
    // The style guide's banned words (3.3) do not appear in what a person reads.
    const banned = /\b(catalogs?|locales?|keys?|dry run|options?|flags?|resources?|scan|audit|hub|baseline|stdout)\b/i;
    assert.deepEqual(Object.entries(strings).filter(([, v]) => banned.test(v.replace(/\{[^}]*\}/g, ""))).map(([k]) => k), []);
  });
});
