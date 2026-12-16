/*
 * The project choices where they are used (settings UI plan section 4.5, step 8): Audit > Overview
 * (which variety, regional English from rules, the US spelling lists, languages in background runs)
 * and Run > Translate (tone, online services, reuse, background runs). Controllers and screens, with
 * fakes: the settings fixture (catalog and projects[]) and the project settings fixture. No process,
 * model or real settings file; every run is a fake that records its arguments.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, PrereqData, ProjectConfig } from "../../src/checks/types";
import { INVENTORY } from "../../src/inventory";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext, TabController } from "../../src/screens/tab";
import { OverviewState, controller as overview } from "../../src/screens/tabs/overview";
import { MAX_ENTRY, MAX_LIST_CHARS } from "../../src/screens/tabs/projectSettings";
import { LanguagesState, controller as languages } from "../../src/screens/tabs/languages";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;
const AT = "2026-11-30T19:14:00.000Z";
const SCREENS = path.join(FIXTURES, "screens");
const FOLDER = "D:\\src\\my_app";
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** One fixture file as JSON. */
const fixture = (name: string): Any => JSON.parse(fs.readFileSync(path.join(SCREENS, name), "utf8"));

/** A passed check result. */
const passed = (kind: CheckKind, data: unknown): CheckResult => ({ kind, at: AT, ok: true, data, lastGood: null });

/** The settings fixture with one project's entry changed. */
function settings(project = "my_app", change: Record<string, unknown> = {}): CheckResult {
  const view = fixture("settings.ok.json");
  view.projects = view.projects.map((p: Any) => (p.name === project ? { ...p, ...change } : p));
  return passed("settings", { view, history: null, projects: null });
}

/** The project settings fixture with its `config` changed. */
function projconf(change: Record<string, unknown> = {}): CheckResult {
  const doc = fixture("project-config.ok.json") as ProjectConfig;
  return passed("projconf", { ...doc, config: { ...doc.config, ...change }, save_preview: null });
}

/** One language's tone as the tool reports it (`register_languages`), with the parts a test sets. */
const toneRow = (over: Record<string, unknown>): Record<string, unknown> => ({ value: null, source: "none", from: null, own: null,
  unset: "none", unset_from: null, hand: false, default: "formal", some_texts: 0, ...over });

/**
 * D8 like the owner's tablet app: German in own words, Spanish informal with es-MX inheriting it, French and
 * Arabic with no tone (two missing) and one rule for some texts only.
 */
const TONES = { locales: ["de", "es", "es-MX", "fr"], register_max: 600, register_missing: { fr: "formal", ar: "formal" },
  register_languages: {
    de: toneRow({ value: "informal, du, never Sie", source: "own", own: "informal, du, never Sie" }),
    es: toneRow({ value: "informal", source: "own", own: "informal", default: "informal" }),
    "es-MX": toneRow({ value: "informal", source: "base", from: "es", unset: "base", unset_from: "es", default: "informal" }),
    fr: toneRow({ some_texts: 1 }) } };

/**
 * A tab context for one controller. `name` is the open folder's name (the registry name, since the
 * project check is not given); my_app is approved in the fixture, old_site is not.
 */
function rig(tab: TabController, options: { name?: string; checks?: Partial<Record<CheckKind, CheckResult>>;
  outcome?: Partial<RunOutcome> } = {}) {
  const checks: Partial<Record<CheckKind, CheckResult>> = {
    prereq: passed("prereq", PRE), settings: settings(), projconf: projconf(), ...options.checks,
  };
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const requested: string[] = [];
  let data: unknown = null;
  let clicked = false;
  const ctx = {
    t, tab: tab.id, project: { name: options.name || "my_app", folder: FOLDER }, dev: false, translation: true,
    option: () => false,
    check: (kind: CheckKind) => checks[kind] || null,
    requestCheck: (kind: string) => { requested.push(kind); },
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...options.outcome };
    },
    askConfirm: (request: ConfirmRequest) => { asked.push(request); return `c${asked.length}`; },
    confirmData: () => data, get clicked() { return clicked; }, ref: (file: string) => `ref:${file}`, refresh: () => undefined,
    memory: {},
  } as unknown as TabContext;
  /** The user's click on the newest confirmation. */
  const click = async () => {
    data = asked.at(-1)!.data;
    clicked = true;
    await tab.confirm!(`c${asked.length}`, ctx);
    data = null;
    clicked = false;
  };
  return { ctx, runs, asked, requested, click, op: (op: string, args?: unknown) => tab.handle(op, args, ctx) };
}

const ovState = (r: ReturnType<typeof rig>) => overview.state(r.ctx) as OverviewState;
// Work item 8 moved the project choices off Translate: Setup > Languages draws them (runSettings, E1 left out there).
const lgState = (r: ReturnType<typeof rig>) => languages.state(r.ctx) as LanguagesState;
/** A Languages rig with the project check in, so the page draws its parts (not the first-check skeleton). */
// The project check names the registered project, so a test's own name (old_site) is carried into it.
const lgRig = (options: Parameters<typeof rig>[1] = {}) => {
  const project = fixture("project-check.ok.json");
  const named = options.name ? { ...project, project: { ...project.project, name: options.name } } : project;
  return rig(languages, { ...options, checks: { project: passed("project", named), ...options.checks } });
};

describe("project choices: wiring", () => {
  it("both tabs read the settings check; every control is an inventory row naming the tab", () => {
    assert.ok(overview.checks.includes("settings"));
    assert.ok(languages.checks.includes("settings") && languages.checks.includes("projconf"));
    // The run choices moved from Translate to Setup > Languages (item 8); E1 is on Setup > Projects (item 35).
    // W9: Overview is no tab; its project choices are declared by Setup > Languages, which draws them.
    for (const [tab, fns] of [[languages, ["projconf.change", "settings.set", "projects.set_locales"]]] as const) {
      for (const fn of fns) {
        assert.ok(tab.controls.some((c) => c.fn === fn), `${tab.id} declares ${fn}`);
        const row = INVENTORY.find((e) => e.id === fn)!;
        assert.ok(([row.tab, ...(row.also || [])] as string[]).includes(tab.id), `${fn} names ${tab.id}`);
      }
    }
  });
});

describe("Audit > Overview project choices (controller)", () => {
  it("nothing is drawn before the tool sent its catalog; labels and (i) come from the catalog", () => {
    assert.equal(ovState(rig(overview, { checks: { settings: undefined } })).projectSettings, null);
    // An older tool without variety_settings: the old name ticks (WS27 replaces them with the regional row).
    const ps = ovState(rig(overview, { checks: { projconf: projconf({ variety_settings: undefined }) } })).projectSettings!;
    assert.equal(ps.title, "This project's languages");
    // The label names what the row shows (languages with several varieties), not Portuguese and Chinese only.
    assert.equal(ps.varieties!.label, "Regional varieties");
    assert.ok(ps.varieties!.about.length > 20);
    assert.equal(ps.variants!.label, "Make British, Australian and other English from rules");
    assert.equal(ps.runLocales!.label, "Languages in background runs");
    // Only the listed languages with several varieties get a pick; the fixture lists es, fr and zh.
    assert.deepEqual(ps.varieties!.items.map((i) => i.locale).sort(), ["es", "fr", "zh"]);
    assert.deepEqual(ps.varieties!.items.find((i) => i.locale === "zh")!.chosen, []);
    // Approved project: the tool does not hold the copy.
    assert.equal(ps.copyHeld, false);
    assert.equal(ovState(rig(overview, { name: "old_site" })).projectSettings!.copyHeld, true);
  });

  it("variety ticks run set-language-name with TAG=names joined; several can be on; none ticked sends TAG=", async () => {
    // An older tool without variety_settings keeps the old name ticks.
    const r = rig(overview, { checks: { projconf: projconf({ variety_settings: undefined }) } });
    await r.op("projectSetting", { id: "D9", locale: "zh", value: "Traditional Chinese", on: true });
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "set-language-name", "--value", "zh=Traditional Chinese", "--json"]);
    // The projconf check is asked for again, as Add Language does.
    assert.ok(r.requested.includes("projconf"));
    assert.equal(ovState(r).projectSettings!.varieties!.outcome!.line, "Changed. Save to Project to keep it.");
    // An unoffered name, an unlisted language and a click without a tick state change nothing.
    await r.op("projectSetting", { id: "D9", locale: "zh", value: "Klingon", on: true });
    await r.op("projectSetting", { id: "D9", locale: "de", value: "Swiss German", on: true });
    await r.op("projectSetting", { id: "D9", locale: "zh", value: "Traditional Chinese" });
    assert.equal(r.runs.length, 1);
    // One variety on: ticking the other makes both, stored in the offered order whatever the click order.
    const one = rig(overview, { checks: { projconf: projconf({ language_names: { fr: "Canadian French" }, variety_settings: undefined }) } });
    const fr = ovState(one).projectSettings!.varieties!.items.find((i) => i.locale === "fr")!;
    assert.deepEqual(fr.chosen, ["Canadian French"]);
    await one.op("projectSetting", { id: "D9", locale: "fr", value: "European French", on: true });
    assert.deepEqual(one.runs[0].args.slice(4, 7), ["set-language-name", "--value", "fr=European French and Canadian French"]);
    // Both on (a project that ships both): both are read back as ticked; unticking one keeps the other.
    const both = rig(overview, { checks: { projconf: projconf({ language_names: { fr: "European French and Canadian French" }, variety_settings: undefined }) } });
    assert.deepEqual(ovState(both).projectSettings!.varieties!.items.find((i) => i.locale === "fr")!.chosen, ["European French", "Canadian French"]);
    await both.op("projectSetting", { id: "D9", locale: "fr", value: "European French", on: false });
    assert.deepEqual(both.runs[0].args.slice(4, 7), ["set-language-name", "--value", "fr=Canadian French"]);
    // The last untick goes back to the default (empty name); a tick already on changes nothing.
    const last = rig(overview, { checks: { projconf: projconf({ language_names: { zh: "Simplified Chinese" }, variety_settings: undefined }) } });
    await last.op("projectSetting", { id: "D9", locale: "zh", value: "Simplified Chinese", on: true });
    await last.op("projectSetting", { id: "D9", locale: "zh", value: "Simplified Chinese", on: false });
    assert.equal(last.runs.length, 1);
    assert.deepEqual(last.runs[0].args.slice(4, 7), ["set-language-name", "--value", "zh="]);
  });

  it("a pasted list goes in ONE call on stdin and the row says how many were added", async () => {
    const r = rig(overview, { outcome: { json: { counts: { added: 240, already: 12, skipped: 0 }, refused: [] } } });
    const list = Array.from({ length: 252 }, (_, i) => `key_${i}_*`).join("\n");
    await r.op("projectSetting", { id: "D10", addMany: list });
    // One spawn for the whole list; the text is on stdin, not on the command line.
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "english-variants", "--value", "add-keep-many:-", "--json"]);
    assert.equal(r.runs[0].stdin, list);
    assert.equal(ovState(r).projectSettings!.keepKeys!.outcome!.line, "Added 240, 12 already there");
    await r.op("projectSetting", { id: "D11", addMany: "Labor Day, Memorial Day" });
    assert.equal(r.runs[1].args[6], "add-phrase-many:-");
    // Skipped entries are named in the line.
    const skip = rig(overview, { outcome: { json: { counts: { added: 1, already: 0, skipped: 3 }, refused: [] } } });
    await skip.op("projectSetting", { id: "D10", addMany: "a,b" });
    assert.equal(ovState(skip).projectSettings!.keepKeys!.outcome!.line, "Added 1, 0 already there, 3 skipped");
    // An empty paste changes nothing; a list over the limit is refused in the row and never sent.
    await r.op("projectSetting", { id: "D10", addMany: "  \n " });
    assert.equal(r.runs.length, 2);
    const big = rig(overview);
    await big.op("projectSetting", { id: "D10", addMany: "x".repeat(MAX_LIST_CHARS + 1) });
    assert.equal(big.runs.length, 0);
    assert.match(ovState(big).projectSettings!.keepKeys!.outcome!.line!, /too long/);
  });

  it("the regional English switch runs english-variants enable or disable", async () => {
    const r = rig(overview);
    assert.equal(ovState(r).projectSettings!.variants!.on, true);
    await r.op("projectSetting", { id: "D12", on: false });
    assert.deepEqual(r.runs[0].args.slice(4, 7), ["english-variants", "--value", "disable"]);
    await r.op("projectSetting", { id: "D12", on: "yes" });
    assert.equal(r.runs.length, 1);
  });

  it("the US spelling lists add a typed word and remove a listed one", async () => {
    const r = rig(overview, { checks: { projconf: projconf({ english_variants: { enabled: true, keep_us_keys: ["brand_*"],
      protected_phrases: ["Labor Day"] } }) } });
    const ps = ovState(r).projectSettings!;
    assert.deepEqual([ps.keepKeys!.items, ps.phrases!.items], [["brand_*"], ["Labor Day"]]);
    await r.op("projectSetting", { id: "D10", add: "  legal_* " });
    await r.op("projectSetting", { id: "D10", remove: "brand_*" });
    await r.op("projectSetting", { id: "D11", add: "Memorial Day" });
    await r.op("projectSetting", { id: "D11", remove: "Labor Day" });
    assert.deepEqual(r.runs.map((x) => x.args[6]), ["add-keep:legal_*", "remove-keep:brand_*", "add-phrase:Memorial Day", "remove-phrase:Labor Day"]);
    // Empty, multi-line, already listed or unknown words change nothing.
    await r.op("projectSetting", { id: "D10", add: "   " });
    await r.op("projectSetting", { id: "D10", add: "a\nb" });
    await r.op("projectSetting", { id: "D10", add: "brand_*" });
    await r.op("projectSetting", { id: "D11", remove: "Not listed" });
    assert.equal(r.runs.length, 4);
  });

  it("a refusal in the change document shows in the row, red", async () => {
    const r = rig(overview, { outcome: { ok: false, code: 1, json: fixture("project-config-change.refused.json") } });
    await r.op("projectSetting", { id: "D12", on: false });
    const o = ovState(r).projectSettings!.variants!.outcome!;
    assert.equal(o.level, "problem");
    assert.match(o.line!, /^Not saved\. /);
  });

  it("languages in background runs: a tick runs set-locales with the ticked tags; the last untick sends none (all)", async () => {
    const r = rig(overview);
    const ps = ovState(r).projectSettings!;
    // run_locales is empty in the fixture: none ticked means every language.
    assert.ok(ps.runLocales!.items.every((i) => !i.on));
    await r.op("projectSetting", { id: "E3", locale: "fr", on: true });
    assert.deepEqual(r.runs[0].args, ["projects", "set-locales", "my_app", "fr"]);
    assert.ok(r.requested.includes("settings"));
    const some = rig(overview, { checks: { settings: settings("my_app", { run_locales: ["fr", "de"] }) } });
    await some.op("projectSetting", { id: "E3", locale: "es", on: true });
    await some.op("projectSetting", { id: "E3", locale: "de", on: false });
    assert.deepEqual(some.runs.map((x) => x.args.slice(2)), [["my_app", "de", "es", "fr"], ["my_app", "fr"]]);
    const last = rig(overview, { checks: { settings: settings("my_app", { run_locales: ["fr"] }) } });
    await last.op("projectSetting", { id: "E3", locale: "fr", on: false });
    assert.deepEqual(last.runs[0].args, ["projects", "set-locales", "my_app"]);
    // A language the project does not list is not offered.
    await last.op("projectSetting", { id: "E3", locale: "xx", on: true });
    assert.equal(last.runs.length, 1);
  });
});

describe("Setup > Languages project choices (controller)", () => {
  it("rows come from the catalog; C5-C7 are off with the reason for a project not approved, D8 is not", () => {
    const s = lgState(lgRig()).runSettings!;
    assert.equal(s.title, "How this project is translated");
    // E1 (background runs) is not a control here: it is edited on Setup > Projects (item 35).
    assert.deepEqual([s.tone!.label, s.cloud!.label, s.reuse!.label, s.active],
      ["Tone", "Online services may receive this project's texts", "Reuse translations from other projects", null]);
    assert.deepEqual([s.cloud!.off, s.reuse!.off, s.reuseLocales!.off], [null, null, null]);
    assert.deepEqual([s.cloud!.on, s.reuse!.value], [false, "exact"]);
    const old = lgState(lgRig({ name: "old_site" })).runSettings!;
    assert.deepEqual([old.cloud!.off, old.reuse!.off, old.reuseLocales!.off], ["not_allowed", "not_allowed", "not_allowed"]);
    assert.ok(old.tone);
    assert.equal(lgState(lgRig({ checks: { settings: undefined } })).runSettings, null);
  });

  it("tone runs set-register with TAG=formal|informal or TAG= for Not set", async () => {
    const r = lgRig();
    await r.op("runSetting", { id: "D8", locale: "de", value: "formal" });
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "set-register", "--value", "de=formal", "--json"]);
    const set = lgRig({ checks: { projconf: projconf({ register: { de: "informal" } }) } });
    assert.equal(lgState(set).runSettings!.tone!.items.find((i) => i.locale === "de")!.value, "informal");
    await set.op("runSetting", { id: "D8", locale: "de", value: "" });
    await set.op("runSetting", { id: "D8", locale: "de", value: "casual" });
    assert.deepEqual(set.runs.map((x) => x.args[6]), ["de="]);
  });

  it("tone shows every language's tone in force, saves own words and fills the missing ones in one change", async () => {
    const r = lgRig({ checks: { projconf: projconf(TONES) } });
    const tone = lgState(r).runSettings!.tone!;
    const item = (locale: string) => tone.items.find((i) => i.locale === locale)!;
    // Hand-written words read as Own words with their text, never as Not set; es-MX takes Spanish's tone.
    assert.deepEqual([item("de").value, item("de").text], ["custom", "informal, du, never Sie"]);
    assert.deepEqual([item("es").value, item("es").text], ["informal", "informal"]);
    assert.deepEqual([item("es-MX").value, item("es-MX").source, item("es-MX").text, item("es-MX").fromName, item("es-MX").unsetName],
      ["", "base", "informal", "Spanish", "Spanish"]);
    assert.deepEqual([item("fr").value, item("fr").source, item("fr").defaultTone, item("fr").someTexts], ["", "none", "formal", 1]);
    assert.equal(tone.missing, 2);
    await r.op("runSetting", { id: "D8", act: "fill" });
    assert.deepEqual(r.runs[0].args.slice(4, 7), ["fill-register", "--value", "missing"]);
    // Own words: one line within the tool's limit, only when it differs from the stored words.
    await r.op("runSetting", { id: "D8", locale: "de", value: "custom", text: "informal, du, never Sie" });
    await r.op("runSetting", { id: "D8", locale: "de", value: "custom", text: "a\nb" });
    await r.op("runSetting", { id: "D8", locale: "de", value: "custom", text: "x".repeat(601) });
    await r.op("runSetting", { id: "D8", locale: "de", value: "custom", text: "  du, warm  " });
    assert.deepEqual(r.runs.map((x) => x.args[6]), ["missing", "de=du, warm"]);
    // Nothing missing: the fill click sends nothing.
    const none = lgRig({ checks: { projconf: projconf({ ...TONES, register_missing: {} }) } });
    await none.op("runSetting", { id: "D8", act: "fill" });
    assert.equal(none.runs.length, 0);
  });

  it("online services: on asks with the catalog sentence and saves only from the click; off saves at once", async () => {
    const r = lgRig();
    await r.op("runSetting", { id: "C5", on: true });
    assert.equal(r.asked[0].text, "This project's texts may then be sent to online translation services.");
    // Owner ruling: the switch's click is the go-ahead, so the host redeems the question at once.
    assert.equal(r.asked[0].direct, true);
    assert.equal(r.runs.length, 0);
    // The question is drawn in the row: the state names its id.
    assert.equal(lgState(r).runSettings!.confirmId, "c1");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["settings", "set", "project:my_app", "settings.allow_cloud_engines", "true"]);
    assert.equal(lgState(r).runSettings!.confirmId, null);
    const on = lgRig({ checks: { settings: settings("my_app", { settings: { allow_cloud_engines: true, tm: { share: "exact", locales: {} } } }) } });
    await on.op("runSetting", { id: "C5", on: false });
    assert.equal(on.asked.length, 0);
    assert.deepEqual(on.runs[0].args.slice(3), ["settings.allow_cloud_engines", "false"]);
  });

  it("reuse saves Exact matches or Off; per language saves the language's path, Same as above saves null", async () => {
    const r = lgRig();
    await r.op("runSetting", { id: "C6", value: "off" });
    assert.deepEqual(r.runs[0].args, ["settings", "set", "project:my_app", "settings.tm.share", "\"off\""]);
    await r.op("runSetting", { id: "C6", value: "exact" });
    assert.equal(r.runs.length, 1, "the choice in use saves nothing");
    await r.op("runSetting", { id: "C7", locale: "de", value: "off" });
    assert.deepEqual(r.runs[1].args.slice(3), ["settings.tm.locales.de", "\"off\""]);
    const set = lgRig({ checks: { settings: settings("my_app", { settings: { tm: { share: "exact", locales: { de: "off" } } } }) } });
    assert.equal(lgState(set).runSettings!.reuseLocales!.items.find((i) => i.locale === "de")!.value, "off");
    await set.op("runSetting", { id: "C7", locale: "de", value: "same" });
    assert.deepEqual(set.runs[0].args.slice(3), ["settings.tm.locales.de", "null"]);
    await set.op("runSetting", { id: "C7", locale: "xx", value: "off" });
    assert.equal(set.runs.length, 1);
  });

  it("for a project not approved C5-C7 run nothing and say why in the row", async () => {
    const r = lgRig({ name: "old_site" });
    await r.op("runSetting", { id: "C5", on: true });
    await r.op("runSetting", { id: "C6", value: "off" });
    await r.op("runSetting", { id: "C7", locale: "de", value: "off" });
    assert.equal(r.runs.length + r.asked.length, 0);
    const s = lgState(r).runSettings!;
    for (const row of [s.cloud!, s.reuse!, s.reuseLocales!]) {
      assert.match(row.outcome!.line!, /not allowed yet/);
    }
  });

  it("app details: the suggestion stands in while unset; Save sends only the changed parts, one line each", async () => {
    const r = lgRig();
    const app = lgState(r).runSettings!.app!;
    assert.deepEqual([app.label, app.audienceText.label, app.description, app.suggestion],
      ["What this app is", "Who uses it", "", { text: "A contacts app for small teams.", source: "pubspec.yaml" }]);
    // A pasted line break becomes a space; the empty audience is unchanged, so only the description is sent.
    await r.op("runSetting", { id: "D13", description: "A contacts app\nfor teams.", audience: "" });
    assert.deepEqual(r.runs.map((x) => x.args.slice(3)),
      [["--op", "set-app-description", "--value", "A contacts app for teams.", "--json"]]);
    // Over the tool's limit: refused in the row with the limits, nothing sent.
    await r.op("runSetting", { id: "D13", description: "x".repeat(501), audience: "" });
    assert.equal(r.runs.length, 1);
    assert.match(lgState(r).runSettings!.app!.outcome!.line!, /500 characters/);
    // Saved values: no suggestion; clearing both sends both ops with empty values.
    const set = lgRig({ checks: { projconf: projconf({ context: { description: "Notes", audience: "Students",
      max_description: 500, max_audience: 200, suggestion: null } }) } });
    assert.equal(lgState(set).runSettings!.app!.suggestion, null);
    await set.op("runSetting", { id: "D13", description: "Notes", audience: "Students" });
    assert.equal(set.runs.length, 0);
    assert.equal(lgState(set).runSettings!.app!.outcome!.line, "Already saved.");
    await set.op("runSetting", { id: "D13", description: " ", audience: "" });
    assert.deepEqual(set.runs.map((x) => [x.args[4], x.args[6]]), [["set-app-description", ""], ["set-app-audience", ""]]);
    // A tool older than the field sends no context: no row.
    assert.equal(lgState(lgRig({ checks: { projconf: projconf({ context: undefined }) } })).runSettings!.app, null);
  });

  it("nearby texts (C12): on by default, saves at once both ways without a question, off with the reason when not allowed", async () => {
    const s = lgState(lgRig()).runSettings!;
    assert.equal(s.nearby!.label, "Show nearby texts as examples");
    assert.deepEqual([s.nearby!.on, s.nearby!.off], [true, null]);
    const r = lgRig();
    await r.op("runSetting", { id: "C12", on: false });
    assert.equal(r.asked.length, 0);
    assert.deepEqual(r.runs[0].args, ["settings", "set", "project:my_app", "settings.nearby_texts", "false"]);
    // The value already shown saves nothing.
    await r.op("runSetting", { id: "C12", on: true });
    assert.equal(r.runs.length, 1);
    const off = lgRig({ checks: { settings: settings("my_app", { settings: { nearby_texts: false, tm: { share: "exact", locales: {} } } }) } });
    assert.equal(lgState(off).runSettings!.nearby!.on, false);
    await off.op("runSetting", { id: "C12", on: true });
    assert.deepEqual(off.runs[0].args.slice(3), ["settings.nearby_texts", "true"]);
    // Not approved: drawn off with the reason, and a click runs nothing but says why in the row (UI guide 7.11).
    const old = lgRig({ name: "old_site" });
    assert.equal(lgState(old).runSettings!.nearby!.off, "not_allowed");
    await old.op("runSetting", { id: "C12", on: false });
    assert.equal(old.runs.length, 0);
    assert.match(lgState(old).runSettings!.nearby!.outcome!.line!, /Press Allow Changes/);
  });

  it("format translation files (C13): on by default, saves at once both ways without a question, off with the reason when not allowed", async () => {
    const s = lgState(lgRig()).runSettings!;
    assert.equal(s.format!.label, "Format translation files after a run");
    assert.deepEqual([s.format!.on, s.format!.off], [true, null]);
    const r = lgRig();
    await r.op("runSetting", { id: "C13", on: false });
    assert.equal(r.asked.length, 0);
    assert.deepEqual(r.runs[0].args, ["settings", "set", "project:my_app", "settings.format_json", "false"]);
    // The value already shown saves nothing.
    await r.op("runSetting", { id: "C13", on: true });
    assert.equal(r.runs.length, 1);
    const off = lgRig({ checks: { settings: settings("my_app", { settings: { format_json: false, tm: { share: "exact", locales: {} } } }) } });
    assert.equal(lgState(off).runSettings!.format!.on, false);
    await off.op("runSetting", { id: "C13", on: true });
    assert.deepEqual(off.runs[0].args.slice(3), ["settings.format_json", "true"]);
    // Not approved: drawn off with the reason, and a click runs nothing but says why in the row (UI guide 7.11).
    const old = lgRig({ name: "old_site" });
    assert.equal(lgState(old).runSettings!.format!.off, "not_allowed");
    await old.op("runSetting", { id: "C13", on: false });
    assert.equal(old.runs.length, 0);
    assert.match(lgState(old).runSettings!.format!.outcome!.line!, /Press Allow Changes/);
  });

  it("a refusal by the tool shows its reason and log in the row", async () => {
    const r = lgRig({ outcome: { ok: false, code: 1, reason: "exit", message: "Refused in an agent session.", log: "L" } });
    await r.op("runSetting", { id: "C5", on: true });
    await r.click();
    const o = lgState(r).runSettings!.cloud!.outcome!;
    assert.deepEqual([o.level, o.line, o.logRef], ["problem", "Not saved. Refused in an agent session.", "ref:L"]);
  });
});

describe("project choices (screens)", () => {
  /** screens.html's scripts in a fake window showing one tab's state. */
  function show(section: string, tab: string, state: unknown, files: string[]) {
    const win = new FakeWindow();
    win.useFakeTimers();
    win.document.documentElement.setAttribute("lang", "en");
    const node = win.document.createElement("div");
    node.setAttribute("id", "screen");
    win.document.body.appendChild(node);
    const posted: Any[] = [];
    win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
      setState: () => undefined });
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
    win.advance(0);
    const read = (name: string) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", name), "utf8"));
    const strings = Object.assign({}, JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings.en.json"), "utf8")),
      ...files.map(read));
    const send = (msg: unknown) => { win.emit("message", JSON.parse(JSON.stringify(msg))); win.advance(20); };
    send({ type: "init", section, tabs: [{ id: tab, label: tab, count: null }], active: tab,
      frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
    send({ type: "tab", tab, state: { confirm: null, ...(state as object) }, version: 1 });
    assert.deepEqual(win.warnings, []);
    return { win, root: node as unknown as FakeElement, posted, send };
  }
  const ops = (posted: Any[]) => posted.filter((m) => m.type === "op");
  /** Setup > Languages, where the project choices are drawn (UI plan 4.3a), with every screen catalog. */
  const showLanguages = (state: unknown) => show("setup", "languages", state,
    fs.readdirSync(path.join(DASHBOARD, "strings")).filter((n) => n.endsWith(".en.json")).sort());
  const row = (root: FakeElement, id: string) => root.findAll((e) => e.getAttribute("data-row") === id)[0];

  it("Languages draws the regional row (WS27): base radios, written-in fix, lists and files; clicks send their ops", () => {
    const r = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")), projconf: regionalSettings() } });
    const l = showLanguages(lgState(r));
    const d9 = row(l.root, "D9");
    assert.ok(d9);
    // The default base is labeled; both radios are drawn, the base in force checked.
    const radios = d9.findAll((e) => e.tagName === "input" && e.getAttribute("type") === "radio");
    assert.equal(radios.length, 2);
    assert.ok(d9.textContent.includes("(Default)"));
    radios[1].checked = true;
    radios[1].dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D9", act: "base", locale: "pt", tag: "pt-PT" });
    // other:pt-PT with nothing chosen: the warning names the evidence and has two Written in buttons.
    assert.ok(d9.textContent.includes("14"));
    const written = d9.findAll((e) => e.tagName === "button" && (e.textContent || "").startsWith("Written in "));
    assert.equal(written.length, 2);
    written[1].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D9", act: "writtenIn", locale: "pt", tag: "pt-PT" });
    // The keep-base list is its own list with its own id; the files choice sends set-variety-fallback's op.
    assert.ok(row(l.root, "D9:keep:pt"));
    const files = d9.findAll((e) => e.tagName === "select" && (e.getAttribute("aria-label") || "").startsWith("Regional files of"))[0];
    files.value = "base";
    files.dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D9", act: "fallback", resource: "app", value: "base" });
  });

  it("Languages draws every row with its (i); clicks send their ops", () => {
    // The project check gives the result view the rows are drawn in.
    const r = rig(overview, { checks: {
      project: passed("project", fixture("project-check.ok.json")),
      projconf: projconf({ english_variants: { enabled: true, keep_us_keys: ["brand_*"], protected_phrases: [] }, variety_settings: undefined }) } });
    const state = ovState(r);
    assert.ok(state.projectSettings);
    const l = showLanguages(lgState(r));
    for (const id of ["D9", "D12", "D10", "D11", "E3"]) {
      const node = row(l.root, id);
      assert.ok(node, `row ${id}`);
      const info = node.findAll((e) => e.classList.contains("set-info"))[0];
      const about = node.findAll((e) => e.classList.contains("set-about"))[0];
      assert.equal(about.hidden, true);
      info.click();
      assert.equal(info.getAttribute("aria-expanded"), "true");
      assert.equal(about.hidden, false);
    }
    // Tick boxes, not a dropdown: no select, one checkbox per offered variety, no Not set choice.
    assert.equal(row(l.root, "D9").findAll((e) => e.tagName === "select").length, 0);
    assert.ok(!row(l.root, "D9").textContent.includes("Not set"));
    const pick = row(l.root, "D9").findAll((e) => e.tagName === "input" && e.getAttribute("data-focus") === "ov-variety-zh-Simplified_Chinese")[0];
    pick.checked = true;
    pick.dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D9", locale: "zh", value: "Simplified Chinese", on: true });
    // Both French varieties are offered together.
    assert.equal(row(l.root, "D9").findAll((e) => e.tagName === "input" && (e.getAttribute("data-focus") || "").startsWith("ov-variety-fr-")).length, 2);
    row(l.root, "D12").findAll((e) => e.getAttribute("role") === "switch")[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D12", on: false });
    const input = row(l.root, "D10").findAll((e) => e.tagName === "textarea")[0];
    input.value = "legal_*";
    row(l.root, "D10").findAll((e) => e.tagName === "button" && e.textContent.includes("Add"))[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D10", add: "legal_*" });
    // Several lines or commas go as a list, in one op.
    input.value = "a_*\nb_*, c_*";
    const before = ops(l.posted).length;
    row(l.root, "D10").findAll((e) => e.tagName === "button" && e.textContent.includes("Add"))[0].click();
    // A list is previewed first: nothing is sent until the preview's own Add button.
    assert.equal(ops(l.posted).length, before);
    row(l.root, "D10").findAll((e) => e.tagName === "button" && e.textContent === "Add 2 entries")[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D10", addMany: "a_*\nb_*, c_*" });
    // The import button and its file picker (.txt and .csv) are there for both lists.
    for (const id of ["D10", "D11"]) {
      assert.ok(row(l.root, id).findAll((e) => e.tagName === "button" && e.textContent.includes("Import from File…")).length, `import in ${id}`);
      assert.match(row(l.root, id).findAll((e) => e.tagName === "input" && e.getAttribute("type") === "file")[0].getAttribute("accept")!, /\.txt,\.csv/);
    }
    row(l.root, "D10").findAll((e) => e.classList.contains("set-chip-remove"))[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D10", remove: "brand_*" });
    const tick = row(l.root, "E3").findAll((e) => e.tagName === "input" && e.getAttribute("data-focus") === "ov-run-fr")[0];
    tick.checked = true;
    tick.dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "E3", locale: "fr", on: true });
    assert.ok(l.root.textContent.includes("None ticked: every language takes part."));
  });

  /** The Tone and wording fold of Setup > Languages: its Regional English section holds the held-copy note and its Allow Changes. */
  const regionalPart = (root: FakeElement) => root.findAll((e) => e.getAttribute("data-fold") === "languages.wording")[0];

  it("Languages says the tool keeps the choices while changes are not allowed", () => {
    // The fixture's project check registers my_app (approved), so the tool's flag is laid over here.
    const r = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      settings: settings("my_app", { copy_editable: true }) } });
    assert.equal(ovState(r).projectSettings!.copyHeld, true);
    const l = showLanguages(lgState(r));
    assert.ok(l.root.textContent.includes("kept by the tool until changes to this project are allowed"));
    // Approval unknown (no Review result): the held copy is a plain fact, so no Allow Changes is drawn
    // (a warning with no fix inside would break style guide 7.11).
    const section = regionalPart(l.root);
    assert.ok(section);
    assert.equal(section.findAll((e) => e.tagName === "button" && e.textContent.includes("Allow Changes")).length, 0);
  });

  it("Languages draws Allow Changes inside the held choices only when it can be allowed", () => {
    // The Review result says changes are not allowed and the export folder is inside the project: "needed".
    const review = passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") });
    const r = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      settings: settings("my_app", { copy_editable: true }), review } });
    assert.equal(ovState(r).approval, "needed");
    const l = showLanguages(lgState(r));
    // The warning carries its fix in the same part (style guide 7.11): Allow Changes, sending its op.
    const fix = regionalPart(l.root).findAll((e) => e.tagName === "button" && e.textContent.includes("Allow Changes"))[0];
    assert.ok(fix, "Allow Changes sits in the part");
    fix.click();
    assert.equal(ops(l.posted).at(-1).op, "approveProject");
    // A read-only project (export folder outside it) has nothing to allow: no button.
    const roRig = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      settings: settings("my_app", { copy_editable: true }),
      review: passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.resolve("tool_reports") }) } });
    assert.equal(ovState(roRig).approval, "read_only");
    const ro = showLanguages(lgState(roRig));
    assert.equal(regionalPart(ro.root).findAll((e) => e.tagName === "button" && e.textContent.includes("Allow Changes")).length, 0);
  });

  /** The screen's pure import preview, taken from the fake window the scripts ran in. */
  function previewOf(text: string, items: string[], max = 200): Any {
    const l = show("audit", "overview", { confirm: null }, ["kit.en.json", "overview.en.json"]);
    // JSON round trip: the result is built inside the fake window's realm.
    return JSON.parse(JSON.stringify((l.win as Any).SaropaImportPreview(text, items, max)));
  }

  it("the import preview counts new, listed, repeated and refused entries by the tool's rules", () => {
    const long = "x".repeat(201);
    const p = previewOf(["a", "b", "a", "listed", " ", "bad\u0007", long, "ok one"].join("\n"), ["listed"]);
    assert.deepEqual([p.fresh, p.already, p.repeated, p.rejected], [3, 1, 1, 2]);
    assert.deepEqual(p.samples.fresh, ["a", "b", "ok one"]);
    assert.deepEqual(p.samples.rejected.map((r: Any) => r.reason), ["control", "long"]);
    // A single line splits on commas (a blank part is dropped, not counted); a line break wins over commas.
    assert.equal(previewOf("a, b,, c", []).fresh, 3);
    assert.equal(previewOf("Dear Sir, thank you\nLabor Day", []).fresh, 2);
    // The limit is the one sent with the row: exactly the limit is accepted, one over is refused.
    assert.equal(previewOf("x".repeat(200), []).rejected, 0);
    assert.equal(previewOf("x".repeat(201), []).rejected, 1);
    // Characters, not UTF-16 units: 150 astral characters are 300 units but under the limit.
    assert.equal(previewOf("\u{1F600}".repeat(150), []).rejected, 0);
    // A tab or a no-break space is not printable for the tool, a plain inner space is.
    assert.equal(previewOf("a\tb\nc d\ne f", []).rejected, 2);
  });

  it("the preview limit sent to the screen is the tool's own _MAX_ENTRY", () => {
    const py = fs.readFileSync(path.join(__dirname, "..", "..", "..", "..", "scripts", ".shared", "hub", "cli", "projconf.py"), "utf8");
    assert.equal(Number(/^_MAX_ENTRY = (\d+)/m.exec(py)![1]), MAX_ENTRY);
  });

  it("a paste shows a preview in the card; Add writes once and Cancel writes nothing", () => {
    const r = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      projconf: projconf({ english_variants: { enabled: true, keep_us_keys: ["brand_*"], protected_phrases: [] } }) } });
    const l = showLanguages(lgState(r));
    const d10 = row(l.root, "D10");
    const button = (label: string) => d10.findAll((e) => e.tagName === "button" && e.textContent === label)[0];
    const box = d10.findAll((e) => e.tagName === "textarea")[0];
    const preview = () => d10.findAll((e) => e.classList.contains("ov-import-preview"))[0];
    const before = ops(l.posted).length;
    box.value = "brand_*\nnew_*\nnew_*\n" + "y".repeat(201);
    button("Add Entries").click();
    // Counts, plain sentence for the refused one, two act-named buttons; nothing sent.
    assert.equal(preview().hidden, false);
    for (const label of ["New", "Already in the list", "Repeated in the paste", "Left out"]) { assert.ok(preview().textContent.includes(label), label); }
    assert.ok(preview().textContent.includes("Shorten each to 200 characters or fewer"));
    assert.ok(preview().textContent.includes("over 200 characters"));
    assert.equal(ops(l.posted).length, before);
    // Cancel: preview closes, nothing sent, the paste stays in the box for editing.
    button("Cancel").click();
    assert.equal(preview().hidden, true);
    assert.equal(ops(l.posted).length, before);
    assert.equal(box.value.startsWith("brand_*"), true);
    // Add again, then the preview's Add sends the original text once.
    button("Add Entries").click();
    button("Add 1 entry").click();
    assert.equal(ops(l.posted).length, before + 1);
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D10", addMany: "brand_*\nnew_*\nnew_*\n" + "y".repeat(201) });
    assert.equal(preview().hidden, true);
  });

  it("a paste with nothing new cannot be added, and 5000 entries draw counts and capped samples only", () => {
    const r = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      projconf: projconf({ english_variants: { enabled: true, keep_us_keys: ["brand_*"], protected_phrases: [] } }) } });
    const l = showLanguages(lgState(r));
    const d10 = row(l.root, "D10");
    const box = d10.findAll((e) => e.tagName === "textarea")[0];
    const find = (label: string) => d10.findAll((e) => e.tagName === "button" && e.textContent === label)[0];
    box.value = "brand_*\nbrand_*";
    find("Add Entries").click();
    assert.equal(find("Add 0 entries").disabled, true);
    find("Cancel").click();
    box.value = Array.from({ length: 5000 }, (_, i) => `k${i}_*`).join("\n");
    find("Add Entries").click();
    assert.ok(find("Add 5,000 entries"), "count in the button");
    // Collapsed: three examples inline, no chips; expanded: at most 50 rows, however long the paste.
    const rows = () => d10.findAll((e) => e.classList.contains("ov-import-preview"))[0].findAll((e) => e.tagName === "li").length;
    assert.equal(rows(), 0);
    find("Show more").click();
    assert.equal(rows(), 50);
    assert.ok(d10.textContent.includes("Showing 50 of 5,000"));
    find("Show fewer").click();
    assert.equal(rows(), 0);
  });

  it("a long US spelling list shows its count, a filter and one page with Show more", () => {
    const keys = Array.from({ length: 120 }, (_, i) => `key_${String(i).padStart(3, "0")}_*`);
    const r = rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      projconf: projconf({ english_variants: { enabled: true, keep_us_keys: keys, protected_phrases: [] } }) } });
    const l = showLanguages(lgState(r));
    const d10 = row(l.root, "D10");
    const chips = () => d10.findAll((e) => e.classList.contains("set-chip"));
    // Thousands are never drawn at once: one page of 50 and the count.
    assert.equal(chips().length, 50);
    assert.ok(d10.textContent.includes("120 listed"));
    assert.ok(d10.textContent.includes("Showing 50 of 120"));
    d10.findAll((e) => e.tagName === "button" && e.textContent === "Show more")[0].click();
    assert.equal(chips().length, 100);
    // The filter narrows the whole list, not the page.
    const filter = d10.findAll((e) => e.tagName === "input" && e.getAttribute("data-focus") === "ov-filter-D10")[0];
    filter.value = "key_119";
    filter.dispatch("input");
    assert.equal(chips().length, 1);
    filter.value = "zzz";
    filter.dispatch("input");
    assert.equal(chips().length, 0);
    assert.ok(d10.textContent.includes("Nothing in the list matches."));
    // A short list has no filter box.
    const short = showLanguages(lgState(rig(overview, { checks: { project: passed("project", fixture("project-check.ok.json")),
      projconf: projconf({ english_variants: { enabled: true, keep_us_keys: ["a"], protected_phrases: [] } }) } })));
    assert.equal(row(short.root, "D10").findAll((e) => e.getAttribute("data-focus") === "ov-filter-D10").length, 0);
  });

  /** The Setup > Languages screen with the controller's project choices (moved off Translate by item 8). */
  function translateShow(r: ReturnType<typeof rig>, confirm: unknown = null) {
    return show("setup", "languages", { ...lgState(r), confirm }, ["kit.en.json", "languages.en.json", "translate.en.json", "overview.en.json"]);
  }

  it("Languages draws every row with its (i); clicks send their ops", () => {
    const l = translateShow(lgRig());
    for (const id of ["D8", "C12", "C13", "C5", "C6", "C7"]) {
      assert.ok(row(l.root, id), `row ${id}`);
      assert.ok(row(l.root, id).findAll((e) => e.classList.contains("set-info")).length, `(i) of ${id}`);
    }
    const tone = row(l.root, "D8").findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "translate-D8-de")[0];
    tone.value = "informal";
    tone.dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D8", locale: "de", value: "informal" });
    row(l.root, "C5").findAll((e) => e.getAttribute("role") === "switch")[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "C5", on: true });
    // Owner ruling: the click is the go-ahead, so a widening switch flips at once too (the host redeems its question).
    assert.equal(row(l.root, "C5").findAll((e) => e.getAttribute("role") === "switch")[0].getAttribute("aria-checked"), "true");
    // C12 widens nothing, so its switch flips at once and sends its op.
    const nearbySwitch = row(l.root, "C12").findAll((e) => e.getAttribute("role") === "switch")[0];
    assert.equal(nearbySwitch.getAttribute("aria-checked"), "true");
    nearbySwitch.click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "C12", on: false });
    assert.equal(nearbySwitch.getAttribute("aria-checked"), "false");
    row(l.root, "C6").findAll((e) => e.tagName === "button" && e.textContent === "Off")[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "C6", value: "off" });
    const per = row(l.root, "C7").findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "translate-C7-de")[0];
    per.value = "exact";
    per.dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "C7", locale: "de", value: "exact" });
  });

  it("Languages draws the app details row: the suggestion in the box with its note, Save sends both boxes", () => {
    const l = translateShow(lgRig());
    const app = row(l.root, "D13");
    assert.ok(app.findAll((e) => e.classList.contains("set-info")).length >= 2, "(i) of both parts");
    const boxes = app.findAll((e) => e.tagName === "textarea");
    assert.equal(boxes[0].value, "A contacts app for small teams.");
    assert.ok(app.textContent.includes("Suggested from pubspec.yaml, not saved yet."));
    boxes[1].value = "Office staff";
    app.findAll((e) => e.tagName === "button" && e.textContent === "Save App Details")[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D13", description: "A contacts app for small teams.", audience: "Office staff" });
  });

  it("Languages draws each tone in force, Own words with its box, and the missing-tone note with its fix", () => {
    const l = translateShow(lgRig({ checks: { projconf: projconf(TONES) } }));
    const d8 = row(l.root, "D8");
    const select = (locale: string) => d8.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === `translate-D8-${locale}`)[0];
    const box = (locale: string) => d8.findAll((e) => e.tagName === "input" && e.getAttribute("data-focus") === `translate-tone-text-${locale}`)[0];
    // German's own words stand in their box; the default tone is marked; the region's "none" names its base.
    assert.equal(box("de").value, "informal, du, never Sie");
    assert.ok(select("es").findAll((e) => e.tagName === "option").some((o) => o.textContent === "Informal (default)"));
    assert.ok(select("es-MX").findAll((e) => e.tagName === "option").some((o) => o.textContent === "Same as Spanish"));
    assert.ok(d8.textContent.includes("In use: informal"));
    assert.ok(d8.textContent.includes("1 more rule sets the tone of some texts only. It is kept as written."));
    // Missing tones: neutral info with its fix in the same row (UI guide 7.11).
    assert.ok(d8.textContent.includes("2 languages have no tone, so the model picks one."));
    d8.findAll((e) => e.tagName === "button" && e.textContent.includes("Fill 2 Missing Tones"))[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D8", act: "fill" });
    // Own words opens the box without saving; Save Tone sends the words.
    const posted = ops(l.posted).length;
    select("fr").value = "custom";
    select("fr").dispatch("change");
    assert.equal(ops(l.posted).length, posted);
    box("fr").value = "vous";
    const french = d8.findAll((e) => e.classList.contains("translate-tone")
      && e.findAll((x) => x.getAttribute("data-focus") === "translate-D8-fr").length > 0)[0];
    french.findAll((e) => e.tagName === "button" && e.textContent === "Save Tone")[0].click();
    assert.deepEqual(ops(l.posted).at(-1).args, { id: "D8", locale: "fr", value: "custom", text: "vous" });
  });

  it("Languages draws C5-C7 off with the reason for a project not approved", () => {
    const l = translateShow(lgRig({ name: "old_site" }));
    assert.equal(row(l.root, "C5").findAll((e) => e.getAttribute("role") === "switch")[0].disabled, true);
    assert.equal(row(l.root, "C12").findAll((e) => e.getAttribute("role") === "switch")[0].disabled, true);
    assert.ok(row(l.root, "C12").textContent.includes("Changes to this project are not allowed yet"));
    assert.ok(row(l.root, "C6").findAll((e) => e.tagName === "button" && e.classList.contains("translate-segment")).every((b) => b.disabled));
    assert.ok(row(l.root, "C7").findAll((e) => e.tagName === "select").every((s) => s.disabled));
    assert.ok(row(l.root, "C5").textContent.includes("Changes to this project are not allowed yet"));
  });

  // The screen-level check of the online services question moved with the choices to Setup > Languages, whose
  // own tests own its drawing; the controller block above pins that the question is tied to its row (confirmId).
});

/**
 * WS27 Design 9: the regional varieties row (D9) built from `variety_settings`. Portuguese with pt-BR the
 * default base, pt-PT shipped, texts detected as European (other:pt-PT) and nothing chosen yet.
 */
function regionalSettings(over: Record<string, unknown> = {}) {
  return projconf({ locales: ["de", "pt", "pt-PT"], variety_settings: { pt: {
    base: "pt-BR", explicit: true, default: "pt-BR", choices: ["pt-BR", "pt-PT"], varieties: ["pt-BR", "pt-PT"], listed: ["pt", "pt-PT"],
    bare_listed: true, active: true, adapt: false, enabled: true, keep_base_keys: ["legal_*"], protected_phrases: [],
    written_in: { configured: null, value: null, result: "other:pt-PT", source: "markers", name: null, evidence: { "pt-PT": 14, "pt-BR": 0 } },
    name: null, ...over } }, variety_fallback: [{ resource: "app", value: null, default: "full" }] });
}

/** A Review check result saying whether changes are allowed (the approval the regional row reads). */
const reviewCheck = (approved: boolean) => passed("review", { approval: { approved, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") });

describe("Audit > Overview regional varieties (WS27 controller)", () => {
  it("replaces the old name ticks; base, regions, written-in, lists and files come from the tool", () => {
    const ps = ovState(rig(overview, { checks: { projconf: regionalSettings() } })).projectSettings!;
    assert.equal(ps.varieties, null);
    const pt = ps.regional!.languages[0];
    assert.equal(pt.locale, "pt");
    assert.deepEqual(pt.bases.map((b) => [b.tag, b.isDefault]), [["pt-BR", true], ["pt-PT", false]]);
    assert.deepEqual(pt.regions.map((r) => [r.tag, r.on]), [["pt-BR", false], ["pt-PT", true]]);
    // other:pt-PT with nothing chosen: a warning whose two buttons name the base and European Portuguese.
    assert.equal(pt.writtenIn!.warn, true);
    assert.deepEqual(pt.writtenIn!.buttons.map((b) => b.tag), ["pt-BR", "pt-PT"]);
    assert.deepEqual(pt.keepBase.items, ["legal_*"]);
    assert.deepEqual(ps.regional!.files, [{ resource: "app", value: "full", isDefault: true, defaultValue: "full" }]);
    assert.equal(ps.regional!.allow, null);
  });

  it("each control runs its projconf op; a base switch that outdates texts asks in the row first", async () => {
    const r = rig(overview, { checks: { projconf: regionalSettings({ written_in: { configured: "pt-BR", value: "pt-BR", result: "match", source: "config",
      name: null, evidence: {} } }) } });
    const args = () => r.runs.at(-1)!.args.slice(4, 7);
    await r.op("projectSetting", { id: "D9", act: "region", locale: "pt", tag: "pt-PT", on: false });
    assert.deepEqual(args(), ["remove-locale", "--value", "pt-PT"]);
    await r.op("projectSetting", { id: "D9", act: "adapt", locale: "pt", on: true });
    assert.deepEqual(args(), ["set-variety-adapt", "--value", "pt=on"]);
    await r.op("projectSetting", { id: "D9", act: "enabled", locale: "pt", on: false });
    assert.deepEqual(args(), ["set-variety-enabled", "--value", "pt=off"]);
    await r.op("projectSetting", { id: "D9", act: "writtenIn", locale: "pt", tag: "pt-PT" });
    assert.deepEqual(args(), ["set-variety-written-in", "--value", "pt=pt-PT"]);
    await r.op("projectSetting", { id: "D9", act: "fallback", resource: "app", value: "base" });
    assert.deepEqual(args(), ["set-variety-fallback", "--value", "app=base"]);
    await r.op("projectSetting", { id: "D9:keep:pt", add: "terms_*" });
    assert.deepEqual(args(), ["add-keep-base", "--value", "pt=terms_*"]);
    await r.op("projectSetting", { id: "D9:phrase:pt", addMany: "Lisboa\nPorto" });
    assert.deepEqual(args(), ["add-variety-phrase-many", "--value", "pt=-"]);
    assert.equal(r.runs.at(-1)!.stdin, "Lisboa\nPorto");
    // Switching the base from pt-BR (the texts' variety) asks first: nothing runs until Switch Base.
    const before = r.runs.length;
    await r.op("projectSetting", { id: "D9", act: "base", locale: "pt", tag: "pt-PT" });
    assert.equal(r.runs.length, before);
    assert.deepEqual(ovState(r).projectSettings!.regional!.confirm, { locale: "pt", language: "Portuguese", tag: "pt-PT", from: "Portuguese (Brazil)" });
    await r.op("projectSetting", { id: "D9", act: "keepBase", locale: "pt" });
    assert.equal(ovState(r).projectSettings!.regional!.confirm, null);
    await r.op("projectSetting", { id: "D9", act: "base", locale: "pt", tag: "pt-PT" });
    await r.op("projectSetting", { id: "D9", act: "switchBase", locale: "pt" });
    assert.deepEqual(args(), ["set-variety-base", "--value", "pt=pt-PT"]);
    // A tag the row did not offer changes nothing.
    const n = r.runs.length;
    await r.op("projectSetting", { id: "D9", act: "base", locale: "pt", tag: "pt-XX" });
    await r.op("projectSetting", { id: "D9", act: "region", locale: "pt", tag: "fr-CA", on: true });
    assert.equal(r.runs.length, n);
  });

  it("Convert and Remove Name fix an old name; Convert needs Allow Changes and says so in the row", async () => {
    const joined = { tag: "pt", text: "European Portuguese and Brazilian Portuguese", kind: "joined",
      convert: { base: "pt-PT", written_in: null, add_locales: ["pt-BR"] } };
    const r = rig(overview, { checks: { projconf: regionalSettings({ name: joined }) } });
    const pt = ovState(r).projectSettings!.regional!.languages[0];
    assert.deepEqual([pt.oldName!.kind, pt.oldName!.base!.tag, pt.oldName!.adds.map((a) => a.tag)], ["joined", "pt-PT", ["pt-BR"]]);
    await r.op("projectSetting", { id: "D9", act: "convert", locale: "pt" });
    assert.deepEqual(r.runs.at(-1)!.args.slice(4, 7), ["convert-language-name", "--value", "pt"]);
    const custom = rig(overview, { checks: { projconf: regionalSettings({ name: { tag: "pt", text: "Portuguese (Angola)", kind: "custom", convert: null } }) } });
    await custom.op("projectSetting", { id: "D9", act: "convert", locale: "pt" });
    assert.equal(custom.runs.length, 0);
    await custom.op("projectSetting", { id: "D9", act: "removeName", locale: "pt" });
    assert.deepEqual(custom.runs.at(-1)!.args.slice(4, 7), ["set-language-name", "--value", "pt="]);
    // Not allowed: Convert runs nothing and the row says where Allow Changes is; region ticks still save.
    const held = rig(overview, { checks: { projconf: regionalSettings({ name: joined }), review: reviewCheck(false) } });
    const view = ovState(held).projectSettings!.regional!;
    assert.equal(view.allow, "needed");
    await held.op("projectSetting", { id: "D9", act: "convert", locale: "pt" });
    assert.equal(held.runs.length, 0);
    assert.match(ovState(held).projectSettings!.regional!.outcome!.line!, /Allow Changes/);
    await held.op("projectSetting", { id: "D9", act: "region", locale: "pt", tag: "pt-BR", on: true });
    assert.deepEqual(held.runs.at(-1)!.args.slice(4, 7), ["add-locale", "--value", "pt-BR"]);
  });
});
