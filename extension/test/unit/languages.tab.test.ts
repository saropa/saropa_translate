/*
 * Setup > Languages (src/screens/tabs/languages.ts and dashboard/js/screens/tabs/languages.js, UI plan 4.3a):
 * the state it builds from the check fixtures, the clicks it hands to Overview's and Translate's actions,
 * the read-only background runs (owner ruling: set on the Projects page), the shared text list place, and
 * what the screen draws. Every run goes to a fake ctx.run, so no process starts, no model runs and nothing
 * is written (repo rules: test with fakes; never the owner go-ahead outside a confirm click).
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, LanguageListsCheck, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { SECTION_TABS } from "../../src/screens/protocol";
import { LanguagesState, controller, languagesState } from "../../src/screens/tabs/languages";
import { manifestPlace } from "../../src/screens/tabs/manifestPlace";
import { keptKey } from "../../src/git/finishModel";
import { FOLDER, fakeCtx, fixture, keptStore, passed, results, screen, siteResults } from "./languagesHarness";

describe("languages controller", () => {
  it("W11: Languages leads Setup, which is the open project only; the machine-wide tabs are on This PC", () => {
    assert.deepEqual(SECTION_TABS.setup, ["languages", "after", "projectSettings"]);
    assert.deepEqual(SECTION_TABS.pc, ["engines", "benchmark", "projects", "helper", "settings"]);
  });

  it("drops a go-to request once the page acted on it, and numbers the next one anew", async () => {
    const { ctx } = fakeCtx(results());
    controller.focus!({ section: "languages" }, ctx);
    assert.deepEqual(languagesState(ctx).focus, { section: "languages", n: 1 });
    // An older number is not the newest request, which is kept.
    await controller.handle("focusDone", { n: 0 }, ctx);
    assert.ok(languagesState(ctx).focus);
    await controller.handle("focusDone", { n: 1 }, ctx);
    assert.equal(languagesState(ctx).focus, null);
    controller.focus!({ section: "languages" }, ctx);
    assert.deepEqual(languagesState(ctx).focus, { section: "languages", n: 2 });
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
  // A Dart package or extension with no Flutter text draws no Flutter rows; a place chosen by hand brings them back.
  it("draws the Flutter rows only for a project with Flutter text, and never says Not found", () => {
    const base = results();
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const conf = fixture<ProjectConfig>("project-config.ok.json");
    const plain = { ...base,
      project: passed("project", { ...check, project: { ...check.project, kind: "vscode_extension" as const } }),
      projconf: passed("projconf", { ...conf, save_preview: null, detected: { ...conf.detected, resources: [] } }) };
    const state = languagesState(fakeCtx(plain).ctx);
    assert.equal(state.place.flutter, false);
    const text = screen({ ...state, confirm: null }).root.textContent;
    assert.ok(!text.includes("Flutter app texts") && !text.includes("Not found"), text);
    // A Flutter project whose place the settings check did not report still says where it comes from.
    const flutter = screen({ ...state, confirm: null, place: { ...state.place, flutter: true } }).root.textContent;
    assert.ok(flutter.includes("Taken from the project's Flutter settings") && !flutter.includes("Not found"), flutter);
  });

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

  it("Add Top 10 adds the missing languages of the list in one add-locales change, skipping those the project has", async () => {
    const { ctx, rec } = fakeCtx(results());
    // The fixture project has de, es, fr, it, ja, ko, pt-BR and zh: of the top 10 only these remain.
    const state = languagesState(ctx);
    assert.deepEqual(state.topLanguages![0].add, ["hi", "ar", "bn", "ru", "ur", "id"]);
    await controller.handle("addTopLanguages", { count: 10 }, ctx);
    assert.equal(rec.runs.length, 1);
    const args = rec.runs[0].args;
    assert.ok(args.includes("add-locales"), args.join(" "));
    assert.equal(args[args.indexOf("--value") + 1], "hi\nar\nbn\nru\nur\nid");
    assert.equal(controller.anchor!("addTopLanguages", { count: 10 }, ctx), "list");
  });

  it("Add Top 20 skips the languages already there and a forged count does nothing", async () => {
    const { ctx, rec } = fakeCtx(results());
    await controller.handle("addTopLanguages", { count: 7 }, ctx);
    assert.equal(rec.runs.length, 0, "only 10 and 20 are lists");
    await controller.handle("addTopLanguages", { count: 20 }, ctx);
    const value = rec.runs[0].args[rec.runs[0].args.indexOf("--value") + 1].split("\n");
    for (const have of ["de", "es", "fr", "it", "ja", "ko", "pt", "zh"]) { assert.ok(!value.includes(have), have); }
    assert.equal(new Set(value).size, value.length, "no tag twice");
  });

  it("disables a button with nothing left to add and names the included languages in its tooltip", () => {
    const base = results();
    const conf = fixture<ProjectConfig>("project-config.ok.json");
    const all10 = ["zh", "hi", "es", "fr", "ar", "bn", "pt", "ru", "ur", "id"];
    const full = { ...conf, save_preview: null, config: { ...conf.config, locales: all10 } } as ProjectConfig;
    const state = languagesState(fakeCtx({ ...base, projconf: passed("projconf", full) }).ctx);
    assert.deepEqual(state.topLanguages![0].add, []);
    const s = screen({ ...state, confirm: null });
    const button = s.root.findAll((e) => e.tagName === "button" && e.textContent.includes("Add Top 10 Languages"))[0];
    assert.ok(button.disabled, "disabled");
    assert.ok((button.getAttribute("title") || "").startsWith("Already included: "), button.getAttribute("title") || "");
    assert.ok((button.getAttribute("title") || "").includes("(zh)"));
    const top20 = s.root.findAll((e) => e.tagName === "button" && e.textContent.includes("Add Top 20 Languages"))[0];
    assert.ok(!top20.disabled, "the top 20 still has languages to add");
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
    assert.equal(controller.anchor!("keepDefaults", null, ctx), "selected");
    await controller.handle("keepDefaults", null, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "use-default-languages", "--value", "keep", "--json"]);
    assert.ok(!rec.runs[0].ownerGo);
    assert.equal(languagesState(ctx).defaultsNote?.level, "ok");
    // The line under Keep says the result, so the run bar steps aside once the run ends (no sentence said twice).
    assert.equal(rec.runs[0].resultInTab, true);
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

  // Bugs: run failure causes, remaining gaps. The run bar steps aside after the run (resultInTab), so a failed Keep or
  // name change keeps the log on its own line, and the screen draws Open Log there.
  it("a failed Keep or name change says its reason once, on its own line with Open Log", async () => {
    const fromDefaults = (): Partial<Record<CheckKind, CheckResult>> => {
      const r = siteResults();
      const pc = r.projconf!.data as ProjectConfig;
      return { ...r, projconf: passed("projconf", { ...pc, config: { ...pc.config, locales_from_defaults: true } }) };
    };
    const { ctx, rec } = fakeCtx(fromDefaults(), { memory: {} });
    ctx.run = async (request) => {
      rec.runs.push(request);
      return { ok: false, code: 1, reason: "exit", json: null, log: "L.log", summary: "The disk is full. Free some space, then try again." } as Awaited<ReturnType<typeof ctx.run>>;
    };
    await controller.handle("keepDefaults", null, ctx);
    await controller.handle("addDnt", { term: "Isar" }, ctx);
    assert.deepEqual(rec.runs.map((r) => r.resultInTab), [true, true]);
    const s = languagesState(ctx);
    assert.deepEqual(s.defaultsNote, { level: "problem", line: "The disk is full. Free some space, then try again.", logRef: "ref:L.log" });
    assert.equal(s.dnt?.note?.logRef, "ref:L.log");
    const drawn = screen({ ...s, confirm: null });
    const without = screen({ ...s, defaultsNote: null, dnt: { ...s.dnt!, note: null }, confirm: null });
    assert.deepEqual(drawn.errors, []);
    assert.equal(drawn.buttons("Open Log").length - without.buttons("Open Log").length, 2, "one Open Log per failed line");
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

describe("languages screen", () => {
  const stateFor = (over: Partial<LanguagesState> = {}) => ({ ...languagesState(fakeCtx(results()).ctx), ...over, confirm: null });

  it("draws the headline, the rows and the found text list place, with Translate as the one primary", () => {
    const s = screen(stateFor());
    assert.deepEqual(s.errors, []);
    const text = s.root.textContent;
    assert.ok(text.includes("my_app: translated into 8 languages"), text.slice(0, 200));
    assert.ok(text.includes("German") && text.includes("99% translated"));
    assert.ok(text.includes("lib/l10n") && text.includes("(found automatically)"));
    // Density limit: the backup sentence is the (i) tooltip of the changes section, with the same words.
    assert.ok(s.root.findAll((e) => e.getAttribute("title") === "Every change keeps a backup.").length === 1);
    assert.deepEqual(s.primaries().map((b) => b.textContent), ["Translate 48 Texts"]);
    s.primaries()[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "openTranslate", args: null });
  });

  // Owner ruling: no sentence repeated on every row. Both checks: one green icon whose words are its tooltip.
  // A missing check is spelled out as muted text with no warning icon (neutral: no button can add a rule).
  it("a row with both checks shows one green icon; a missing check is an (i) tooltip, not a warning", () => {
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
    // The sentence moved to the (i) icon's tooltip (same words, plus the reason); nothing is drawn as a status.
    const tip = de.findAll((e) => (e.getAttribute("class") || "").includes("lang-info"));
    assert.equal(tip.length, 1);
    assert.ok(String(tip[0].getAttribute("title")).startsWith("Ordinals (1st, 2nd) not checked"));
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
    assert.ok(s.root.textContent.includes("Background: on for this project."));
    assert.ok(s.root.textContent.includes("Set on the tool-wide Projects page."));
    assert.equal(s.buttons("Open Projects").length, 0);
    const linked = screen(stateFor({ background: { included: false, projectsPage: true }, runSettings: null }));
    linked.buttons("Open Projects")[0].click();
    assert.deepEqual(linked.posted[linked.posted.length - 1], { type: "op", tab: "languages", op: "openProjects", args: null });
  });
  it("the Git card has two switches that send gitSetting; push says it needs the automatic commit", () => {
    const s = screen(stateFor({ git: { commitAfterReview: false, pushAfterCommit: false, canSave: true, saveFailed: false } }));
    assert.ok(s.root.textContent.includes("Commit the translation files after each run"));
    assert.ok(s.root.textContent.includes("Applies only when the automatic commit above is on."));
    const sw = s.root.findAll((e) => e.getAttribute("role") === "switch" && e.getAttribute("aria-label") === "Push after committing")[0];
    sw.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "gitSetting",
      args: { key: "pushAfterCommit", on: true } });
    const locked = screen(stateFor({ git: { commitAfterReview: true, pushAfterCommit: false, canSave: false, saveFailed: false } }));
    assert.ok(locked.root.textContent.includes("These choices cannot be saved in this window."));
  });

  // UI guide 7.11: a control greyed out only for a running job says why beside it, in the same card.
  it("Keep This List waits on a running job and says why beside the button; idle says nothing", () => {
    const busy = screen(stateFor({ fromDefaults: true, busy: true }));
    const keep = busy.buttons("Keep This List")[0];
    assert.ok(keep.disabled);
    assert.ok(busy.root.textContent.includes("Waits for the current run to finish."));
    const idle = screen(stateFor({ fromDefaults: true }));
    assert.ok(!idle.root.textContent.includes("Waits for the current run to finish."));
  });

  // One fact once per card: the files card has up to four waiting buttons (Choose File, two Change, Find Them
  // Automatically); the reason prints once there and the other buttons point at it (aria-describedby).
  it("the files card prints the waiting reason once for four waiting buttons; each points at it", () => {
    const base = stateFor({ busy: true });
    const place = { ...base.place, canPick: true, flutter: true, chosen: { folder: "D:\\a", template: "D:\\a\\en.arb" } };
    const s = screen({ ...base, place });
    const sections = s.root.findAll((e) => e.classList.contains("lang-section") && e.textContent.includes("Find Both Automatically"));
    // The innermost section holding the whole files card.
    const card = sections[sections.length - 1];
    const lines = card.findAll((e) => e.classList.contains("kit-why"));
    assert.equal(lines.length, 1, "one reason line in the card");
    const waiting = card.findAll((e) => e.tagName === "button" && e.disabled);
    assert.ok(waiting.length >= 4, "four buttons wait");
    const id = lines[0].getAttribute("id");
    waiting.forEach((b) => assert.equal(b.getAttribute("aria-describedby"), id));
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

// W11: the model each language uses moved here from the Models row menu (language first, Undo in the card).
describe("languages: the model for each language (W11)", () => {
  it("declares the per-language model controls and anchors their clicks and Undo in the model card", () => {
    const fns = controller.controls.map((c) => c.fn);
    for (const fn of ["models.choose", "models.clear_locale", "models.locale_undo"]) {
      assert.ok(fns.includes(fn), fn);
    }
    assert.equal(controller.anchor!("useModel", { locale: "de", tag: "x" }, fakeCtx(results()).ctx), "models");
    assert.equal(controller.anchor!("oneClick", "undo:table", fakeCtx(results()).ctx), "models");
  });

  it("says the model list is not read before the engine check answers, and draws a row per language", () => {
    const state = languagesState(fakeCtx(results()).ctx);
    assert.equal(state.localeModels, null);
    const l = screen(state);
    const text = l.root.textContent;
    assert.ok(text.includes("Model for each language"), "the card is drawn");
    assert.ok(text.includes("The downloaded models have not been read yet."));
  });

  /** An engine check holding two downloaded models and the languages that have their own choice. */
  const engineCheck = (own: Record<string, string> | undefined): CheckResult => ({ kind: "engines", at: "2026-12-14T10:00:00Z", ok: true, lastGood: null,
    data: { cli: { models: [
      { tag: "qwen3:8b", model_id: "qwen3", version: "Qwen 3, 8B", installed: true, is_default: true },
      { tag: "gemma3:12b", model_id: "gemma3", version: "Gemma 3, 12B", installed: true, is_default: false }],
    ...(own ? { locale_models: own } : {}) } } as never });

  it("reads each language's current model from the status, by the model's version name", () => {
    const withOwn = languagesState(fakeCtx({ ...results(), engines: engineCheck({ DE: "gemma3:12b", fr: "gone:1b" }) }).ctx);
    // Codes are matched in lowercase; a tag the list no longer knows keeps its tag as the name.
    assert.deepEqual(withOwn.localeModels!.current, { de: "Gemma 3, 12B", fr: "gone:1b" });
    // An older tool sends no locale_models: every language follows the default.
    const older = languagesState(fakeCtx({ ...results(), engines: engineCheck(undefined) }).ctx);
    assert.deepEqual(older.localeModels!.current, {});
  });

  it("names the default model in the status", () => {
    const state = languagesState(fakeCtx({ ...results(), engines: engineCheck({ de: "gemma3:12b" }) }).ctx);
    assert.equal(state.localeModels!.defaultName, "Qwen 3, 8B");
    assert.deepEqual(state.localeModels!.currentTags, { de: "gemma3:12b" });
  });

  /** The select of one language's model row, found by the row's locale (the languages list shares the row class). */
  const modelSelect = (base: LanguagesState, locale: string) => screen({ ...base, confirm: null }).root
    .findAll((e) => e.getAttribute("class") === "lang-row").filter((r) => r.dataset.locale === locale)
    .flatMap((r) => r.findAll((e) => e.tagName === "select"))[0];

  it("the first option names the default model and is selected when no model is chosen; a chosen model is selected instead", () => {
    const base = languagesState(fakeCtx({ ...results(), engines: engineCheck({ de: "gemma3:12b" }) }).ctx);
    const fr = modelSelect(base, "fr");
    assert.equal(fr.findAll((e) => e.tagName === "option")[0].textContent, "Default (Qwen 3, 8B)");
    assert.equal(fr.value, "");
    assert.equal(modelSelect(base, "de").value, "gemma3:12b");
  });

  it("applies a pick at once with no Use Model or Use the Default button; the Default option clears the override", () => {
    const base = languagesState(fakeCtx({ ...results(), engines: engineCheck({ de: "gemma3:12b" }) }).ctx);
    const s = screen({ ...base, confirm: null });
    assert.equal(s.buttons("Use Model").length, 0);
    assert.equal(s.buttons("Use the Default").length, 0);
    const de = s.root.findAll((e) => e.getAttribute("class") === "lang-row").filter((r) => r.dataset.locale === "de")
      .flatMap((r) => r.findAll((e) => e.tagName === "select"))[0];
    de.value = "";
    de.dispatch("change");
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "defaultModel", args: { locale: "de" } });
  });
});

// The project's own language lists (project check `language_lists`): the sentence is shown once, and competing files get a
// picker whose pick is stored as the project's explicit lists (op set-locale-lists), with the refusal naming the file.
describe("languages: the language lists card", () => {
  const withLists = (lists: LanguageListsCheck): Partial<Record<CheckKind, CheckResult>> => {
    const r = results();
    const check = r.project!.data as ProjectCheck;
    return { ...r, project: passed("project", { ...check, language_lists: lists }) };
  };
  const FOUND: LanguageListsCheck = { state: "found", text: "New languages are added to your language lists automatically (a.py).", file: "", files: ["a.py"] };
  const COMPETING: LanguageListsCheck = { state: "unclear", text: "New languages cannot be added to your language lists automatically (b.py: two tables).",
    file: "b.py", files: ["a.py"], choices: [{ kind: "python", files: ["a.py", "b.py"], best: "b.py" }] };
  const UNREADABLE: LanguageListsCheck = { state: "unclear", text: "New languages cannot be added to your language lists automatically (x.gradle: not a list). Add them there yourself.",
    file: "x.gradle", files: [], choices: [] };
  const stateOf = (r: Partial<Record<CheckKind, CheckResult>>) => ({ ...languagesState(fakeCtx(r).ctx), confirm: null });

  it("says nothing without the check's field (older tool, or the settings check off)", () => {
    assert.equal(languagesState(fakeCtx(results()).ctx).lists, null);
    assert.ok(!screen(stateOf(results())).root.textContent.includes("Language lists"));
  });

  it("shows the check's sentence once, as plain information with no button, when the lists are found", () => {
    const s = screen(stateOf(withLists(FOUND)));
    assert.equal(s.root.textContent.split("New languages are added to your language lists automatically").length, 2, "the sentence once");
    assert.equal(s.buttons("Use This File").length, 0);
  });

  it("competing files: a warning card with the picker, the suggested file checked, and Use This File as its fix", () => {
    const s = screen(stateOf(withLists(COMPETING)));
    const text = s.root.textContent;
    assert.ok(text.includes("Several files list the project's languages."));
    assert.ok(text.includes("a.py") && text.includes("b.py"));
    assert.ok(text.includes("Suggested"));
    // The check's own sentence is not repeated beside the picker.
    assert.ok(!text.includes("two tables"));
    s.buttons("Use This File")[0].click();
    // Nothing was changed by hand: the suggested file is what is sent.
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "chooseLists", args: { files: ["b.py"] } });
  });

  it("an unreadable list (no competing files) is the check's sentence, which names the file and what to do; no picker", () => {
    const s = screen(stateOf(withLists(UNREADABLE)));
    assert.ok(s.root.textContent.includes("x.gradle: not a list). Add them there yourself."));
    assert.equal(s.buttons("Use This File").length, 0);
  });

  it("a pick runs set-locale-lists with the files one per line, in the card's own run, and the result line says it", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(withLists(COMPETING), { memory });
    assert.equal(controller.anchor!("chooseLists", { files: ["a.py"] }, ctx), "lists");
    await controller.handle("chooseLists", { files: ["a.py", "src/b.dart"] }, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "set-locale-lists", "--value", "a.py\nsrc/b.dart", "--json"]);
    assert.ok(!rec.runs[0].ownerGo);
    assert.equal(rec.runs[0].resultInTab, true);
    const note = languagesState(ctx).lists?.note;
    assert.equal(note?.level, "ok");
    assert.ok(note?.line.includes("Save to the project"));
  });

  it("a refused pick shows the tool's sentence (which names the file to edit) in the card; an empty pick runs nothing", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(withLists(COMPETING), { memory });
    ctx.run = async (request) => {
      rec.runs.push(request);
      return { ok: false, code: 1, reason: "exit", json: { refused: [{ reason_key: "projconf.refused.lists_unclear",
        reason: "New languages cannot be added (c.py: two tables). Open that file and add each new language yourself." }] },
        log: "L.log", summary: "" } as Awaited<ReturnType<typeof ctx.run>>;
    };
    await controller.handle("chooseLists", { files: ["a.py"] }, ctx);
    assert.deepEqual(languagesState(ctx).lists?.note, { level: "problem",
      line: "New languages cannot be added (c.py: two tables). Open that file and add each new language yourself." });
    const empty = fakeCtx(withLists(COMPETING), { memory: {} });
    await controller.handle("chooseLists", { files: [] }, empty.ctx);
    assert.equal(empty.rec.runs.length, 0);
    assert.equal(languagesState(empty.ctx).lists?.note?.level, "problem");
  });
});
