/*
 * Overview's parts (dashboard/js/screens/tabs/overview.js) in the fake DOM, fed with the state the real controller
 * builds from the contract fixtures. W9: Overview is no tab any more; its parts are drawn by the Translate home (the
 * language table), Problems (the Repairs needed card) and Setup > Languages (the settings notes, the save bar). A
 * test tab (PARTS_TAB) draws them here the way those screens do: the language rows with flag, status and menu,
 * sorting, the change note, the chart of progress over time, the suggestion cards, the notes and the save bar, with
 * the inline confirm next to what asked. The headline, its primary button and the cards that replaced the whole
 * result left with Overview's tab (the home's own steps and cards have their own tests).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, OverviewHistory, PrereqData, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { GEAR_OPTIONS } from "../../src/screens/protocol";
import { TabContext } from "../../src/screens/tab";
import { OverviewState, overviewState } from "../../src/screens/tabs/overview";
import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const NOW = new Date(2026, 10, 30, 9, 0, 0).getTime();
const FOLDER = "D:\\src\\my_app";
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** One fixture file of contract C-D. */
function fixture<T = unknown>(name: string): T {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8")) as T;
}

/** The screen catalog as the extension merges it: strings.en.json plus every fragment. */
function strings(): Record<string, string> {
  const merged = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings.en.json"), "utf8"));
  for (const name of fs.readdirSync(path.join(DASHBOARD, "strings")).filter((n) => n.endsWith(".en.json")).sort()) {
    Object.assign(merged, JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", name), "utf8")));
  }
  return merged;
}

/** A passed result. */
function passed<T>(kind: CheckKind, data: T): CheckResult<T> {
  return { kind, at: new Date(NOW - 2 * 60 * 1000).toISOString(), ok: true, data, lastGood: null };
}

/** The controller's state for the usual fixtures, with changes laid over. */
function state(over: Partial<Record<CheckKind, CheckResult>> = {}, memory: Record<string, unknown> = {}, extra: Partial<OverviewState> = {}): OverviewState {
  const checks: Partial<Record<CheckKind, CheckResult>> = {
    prereq: passed("prereq", PRE),
    project: passed("project", fixture<ProjectCheck>("project-check.ok.json")),
    history: passed("history", { name: "my_app", progress: fixture("progress-view.ok.json"), bad: fixture("bad-translations.ok.json") } as OverviewHistory),
    projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.ok.json"), save_preview: null }),
    review: passed("review", fixture("redo-attention.ok.json")),
    ...over,
  };
  const ctx = {
    t, tab: "translate", project: { name: "my_app", folder: FOLDER }, dev: false, translation: true,
    option: (k: string) => !!GEAR_OPTIONS[k], check: (k: CheckKind) => checks[k] || null, ref: (f: string) => "ref:" + f, memory,
  } as unknown as TabContext;
  return { ...overviewState(ctx), ...extra };
}

/** The scripts screens.html loads, in its order. */
function screenScripts(): string[] {
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  return Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
}

/** The tab that stands in for the screens drawing Overview's parts (a real tab id; its own script is replaced). */
const TAB = "issues";

/**
 * The stand-in tab: the language table (as the home draws it), the suggestion cards (as Problems draws them), the
 * notes and the save bar (as Setup > Languages draws them). The open question of a row is placed into that row's
 * run slot, as the home's placer does.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function partsTab(win: any) {
  let holder: FakeElement | null = null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let table: any = null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const cards: Record<string, any> = {};
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let chart: any = null;
  let cardBox: FakeElement, notesBox: FakeElement, saveBox: FakeElement;
  return {
    mount: (node: FakeElement) => {
      const el = win.SaropaKit.el;
      holder = el("div", { class: "kit-tab ov" });
      cardBox = el("div", { class: "ov-cards" });
      notesBox = el("div", { class: "ov-notes-holder" });
      saveBox = el("div", { class: "ov-save-slot" });
      node.appendChild(holder!);
    },
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    update: (s: any, ctx: any) => {
      const P = win.SaropaOverviewParts;
      if (!table) {
        table = P.languageTable(ctx);
        holder!.appendChild(saveBox);
        holder!.appendChild(table.node);
        holder!.appendChild(cardBox);
        holder!.appendChild(notesBox);
      }
      table.update(s, s.confirm ? { ...s.confirm, anchor: s.confirmFor } : null);
      // Progress over time, its own section now (Translate > Status draws it).
      if (!chart) {
        chart = P.progressSection("Progress over time");
        holder!.appendChild(chart.node);
      }
      chart.update(s);
      saveBox.replaceChildren(P.saveBar(s, ctx));
      const seen: Record<string, boolean> = {};
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (s.cards || []).forEach((c: any) => {
        seen[c.id] = true;
        const part = cards[c.id] || (cards[c.id] = P.makeCard(c.id, ctx));
        part.update(c, s);
        cardBox.appendChild(part.node);
      });
      Object.keys(cards).forEach((id) => { if (!seen[id]) { cards[id].node.remove(); delete cards[id]; } });
      P.notesPart(s, notesBox, ctx);
      // A row's question goes into that row's run slot (the home's kit.confirmPlacer does this by the anchor).
      if (s.confirm && String(s.confirmFor || "").startsWith("lang:")) {
        const slot = holder!.findAll((n) => n.classList.contains("run-slot") && n.dataset.anchor === s.confirmFor)[0];
        if (slot) { slot.appendChild(ctx.confirmBar({ id: s.confirm.id, text: s.confirm.text, label: s.confirm.action })); }
      }
    },
  };
}

/** A loaded screen on the stand-in tab that draws Overview's parts. */
function load(dev = false) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  let saved: unknown = undefined;
  win.acquireVsCodeApi = () => ({
    postMessage: (msg: unknown) => { posted.push(JSON.parse(JSON.stringify(msg))); },
    getState: () => saved,
    setState: (s: unknown) => { saved = s; },
  });
  runScripts(win, screenScripts());
  (win.SaropaScreen as { register(id: string, impl: object): void }).register(TAB, partsTab(win));
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const kit = win.SaropaKit as Record<string, any>;
  kit.setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: TAB, dev, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: TAB, label: "Issues", count: null }, { id: "problems", label: "Problems", count: 9 }, { id: "reports", label: "Reports", count: null }],
    frame: { project: { name: "my_app", folder: FOLDER }, checkedAt: null, rechecking: { label: "Reading German", done: 1, total: 8 }, run: null, tabs: [] } });
  let version = 0;
  const panel = screen.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === TAB)[0];
  return {
    win, posted, panel, setSaved: (s: unknown) => { saved = s; },
    tab: (s: unknown) => send({ type: "tab", tab: TAB, version: ++version, state: s }),
  };
}

const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));
const one = (root: FakeElement, name: string) => {
  const found = byClass(root, name);
  assert.ok(found.length > 0, "no element with class " + name);
  return found[0];
};
const visible = (el: FakeElement) => {
  let at: FakeElement | null = el;
  while (at) {
    if (at.hidden) { return false; }
    at = at.parentNode;
  }
  return true;
};
const ops = (posted: Record<string, unknown>[]) => posted.filter((m) => m.type === "op");

/** The approval answer of a project that is not approved; read-only when the tool says it never writes it. */
function readOnlyOr(readOnly: boolean): Record<string, unknown> {
  return { approved: false, name: "my_app", ...(readOnly ? { protected: true } : {}) };
}

describe("overview screen", () => {
  // Changes not allowed: no write is offered; Allow Changes sits only in the cards it blocks (plan 5.1, item 4).
  // W9: the Repairs needed card is drawn on Problems; Overview's headline left with its tab.
  it("offers Allow Changes only in the held cards while the project may not be written", () => {
    for (const readOnly of [false, true]) {
      const l = load();
      l.tab(state({ review: passed("review", { approval: readOnlyOr(readOnly) }) }));
      const primaries = blueButtons(l.panel).filter((el) => visible(el));
      // The approval never takes a primary place: the held card's button is secondary.
      assert.deepEqual(primaries.map((b) => b.textContent.trim()), []);
      // Only Repairs writes from Overview; Few texts left hands over to Translate (UI plan 4.6).
      byClass(l.panel, "ov-card").filter((c) => c.getAttribute("data-card") === "repairs").forEach((c) => {
        const buttons = c.findAll((el) => el.tagName === "button");
        // UI guide 7.11: a held card carries its fix. Not approved: one secondary Allow Changes button.
        // Read-only: nothing can be allowed, so no button, a neutral status and the plain reason.
        assert.deepEqual(buttons.map((b) => b.textContent.trim()), readOnly ? [] : ["Allow Changes"]);
        assert.ok(!buttons.some((b) => b.classList.contains("btn-primary")), "the headline keeps the one primary button");
        assert.equal(one(c, "kit-status").classList.contains("level-neutral"), readOnly);
        if (readOnly) { assert.match(c.textContent, /never changes this project/); }
      });
      if (!readOnly) {
        // The card's own button sends the approval op.
        byClass(l.panel, "ov-card").find((c) => c.getAttribute("data-card") === "repairs")!.findAll((el) => el.tagName === "button")[0].click();
        assert.equal(ops(l.posted).at(-1)!.op, "approveProject");
      }
    }
  });

  // UI guide 7.11: a button greyed out only because a run is under way says so beside it, in the same card.
  it("a held card's Allow Changes waits on a running job and says why beside it; idle shows no reason line", () => {
    const review = passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") });
    const busy = load();
    busy.tab({ ...state({ review }), busy: true } as OverviewState);
    const card = byClass(busy.panel, "ov-card").find((c) => c.getAttribute("data-card") === "repairs")!;
    assert.ok(card.findAll((el) => el.tagName === "button" && el.textContent === "Allow Changes")[0].disabled, "waits while a run goes");
    assert.match(card.textContent, /Waits for the current run to finish\./);
    const idle = load();
    idle.tab(state({ review }));
    assert.doesNotMatch(idle.panel.textContent, /Waits for the current run to finish\./);
  });

  // One fact once per card: every waiting button in the repairs card points at one reason line.
  it("a card with several waiting buttons shows the reason once and the buttons point at it", () => {
    const review = passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.join(FOLDER, "reports") });
    const busy = load();
    busy.tab({ ...state({ review }), busy: true } as OverviewState);
    const card = byClass(busy.panel, "ov-card").find((c) => c.getAttribute("data-card") === "repairs")!;
    const lines = card.findAll((el) => el.classList.contains("kit-why"));
    assert.ok(lines.length <= 1, "at most one reason line in the card");
    const waiting = card.findAll((el) => el.tagName === "button" && el.disabled);
    assert.ok(waiting.length >= 1);
    if (lines.length === 1) {
      waiting.forEach((b) => assert.equal(b.getAttribute("aria-describedby"), lines[0].getAttribute("id")));
    }
  });

  // UI guide 7.11: the Save bar and the settings section are yellow while changes are not allowed; each
  // carries Allow Changes itself (read-only: neutral with the reason, no button).
  it("gives the Save bar and the held settings their own Allow Changes, neutral when read-only", () => {
    for (const readOnly of [false, true]) {
      const l = load();
      l.tab(state({ review: passed("review", { approval: readOnlyOr(readOnly) }),
        projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"),
          save_preview: { diff: [{ field: "locales", before: [], after: ["ko-KR"] }], refused: [] } }) }));
      const bar = one(l.panel, "ov-save");
      assert.deepEqual(bar.findAll((el) => el.tagName === "button").map((b) => b.textContent.trim()), readOnly ? [] : ["Allow Changes"]);
      assert.equal(bar.classList.contains("level-neutral"), readOnly);
      assert.equal(bar.classList.contains("level-attention"), !readOnly);
      assert.equal(/cannot be saved/.test(bar.textContent), readOnly);
    }
  });

  // W9: the change since the last check sits above the language rows (it was the headline's).
  it("draws the change since the last check above the rows", () => {
    const l = load();
    l.tab(state());
    assert.match(one(l.panel, "ov-change-item").textContent, /^German since .+: 2 new problems, 4 missing texts filled$/);
  });

  // Owner report: "Broken: 394 · Warnings: 1,470 · Missing: 5,869" said nothing about what or why.
  it("says on a language row what is wrong and why, each with the button that opens those texts", () => {
    const l = load();
    const base = state();
    const languages = base.languages.map((r) => r.locale === "de" ? { ...r, broken: 394, warnings: 0, missing: 2,
      reasons: [{ kind: "placeholder_changed" as const, severity: "broken" as const, count: 394 }] } : r);
    l.tab({ ...base, languages });
    const de = byClass(l.panel, "ov-row").find((r) => r.getAttribute("data-locale") === "de")!;
    // Merged with fix/broken: one line per count, the reason as a button that opens those texts.
    const lines = byClass(de, "ov-row-line");
    assert.ok(lines.length >= 2);
    assert.ok(lines[0].textContent.includes("394 texts are translated wrongly"));
    const reason = lines[0].findAll((el) => el.tagName === "button")[0];
    assert.equal(reason.textContent.trim(), "Placeholder changed: 394");
    reason.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "showProblems",
      args: { locale: "de", severity: "broken", kind: "placeholder_changed" } });
    assert.ok(lines[1].textContent.includes("2 texts are not translated yet"));
  });

  it("lists every language with flag, name, completeness, status and a menu of what applies", () => {
    const l = load();
    l.tab(state());
    const rows = byClass(l.panel, "ov-row");
    assert.deepEqual(rows.map((r) => r.getAttribute("data-locale")), ["zh", "fr", "de", "it", "ja", "ko", "pt-BR", "es"]);
    const de = rows[2];
    assert.equal(one(de, "ov-row-name").textContent, "German");
    assert.equal(one(de, "ov-row-pct").textContent, "98% complete");
    // One signal per status: the badge word; no colored border class on the row.
    assert.ok(!de.classList.contains("level-problem"));
    // Only non-zero counts (German has no warnings or missing texts in the fixture sum shown here).
    assert.ok(!one(de, "ov-row-counts").textContent.includes(": 0"), "no zero counts");
    assert.equal(one(de, "kit-status-word").textContent, "Needs repair");
    assert.ok(byClass(de, "kit-flag").length === 1, "a flag");
    const button = one(de, "kit-menu-button");
    assert.equal(button.getAttribute("aria-label"), "More actions for German");
    button.click();
    const items = l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").map((el) => el.textContent);
    // Remove Language moved to Setup > Languages; Change Languages links there (UI plan 4.3a). W9: Translate Missing
    // became the row's Translate Only, and the repair and cleanup items moved to Problems.
    // Every item names the row's language, so it reads on its own.
    assert.deepEqual(items, ["Show German in Review", "Open Problems for German", "Export Open German Texts for AI", "Export German Report", "Change Languages"]);
    l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem")[1].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "menu", args: { locale: "de", item: "show_problems" } });
    one(de, "kit-menu-button").click();
    l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").at(-1)!.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "openLanguages", args: null });
    // A clean language offers only what applies to it.
    const it_ = rows[3];
    one(it_, "kit-menu-button").click();
    const itItems = l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").map((el) => el.textContent);
    assert.deepEqual(itItems, ["Open Problems for Italian", "Export Open Italian Texts for AI", "Export Italian Report", "Change Languages"]);
  });

  // Owner report: "Broken texts" said nothing. The row names what is wrong by cause, opens those texts
  // and carries the fix; during a run it says the counts are from the last check and offers no write.
  // W9 (UX redesign 7.2): the closed row's fix is Fix {n} in Problems, which opens them; it writes nothing, so a run
  // does not hold it. The home's state carries `only` (its Translate Only buttons), which the tests pass as the home does.
  it("names a row's wrong texts by cause, opens them and offers Fix in Problems, also during a run", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 3, warnings: 2, missing: 4, running: false,
      menu: ["translate_missing", "repair", "show_problems"] as OverviewState["languages"][number]["menu"], off: {},
      reasons: [{ severity: "broken" as const, kind: "placeholder_changed" as const, count: 2 },
        { severity: "broken" as const, kind: "garbage" as const, count: 2 },
        { severity: "warning" as const, kind: "english_left" as const, count: 2 }] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, only: {}, languages: [german] });
    const row = () => byClass(l.panel, "ov-row")[0];
    const labels = () => one(row(), "ov-row-counts").findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());
    // UI plan 5.3: the row starts closed, its one fix on the closed row; the toggle opens the lines.
    const toggle = one(row(), "ov-row-toggle");
    assert.equal(toggle.getAttribute("aria-expanded"), "false");
    assert.ok(!visible(one(row(), "ov-row-counts")), "closed: the lines are hidden");
    toggle.click();
    assert.equal(toggle.getAttribute("aria-expanded"), "true");
    assert.ok(visible(one(row(), "ov-row-counts")));
    assert.match(one(row(), "ov-row-counts").textContent, /3 texts are translated wrongly/);
    assert.match(one(row(), "ov-row-counts").textContent, /counted under both/);
    // The fix is not repeated in the lines; "Review" belongs to the Review tab, so the doubtful texts are "Check".
    // Owner report: row links are short ("Check 2 Warnings", "Translate 4"); the tooltip and accessible name keep the
    // whole act with the language.
    assert.deepEqual(labels(), ["Placeholder changed: 2", "Damaged text: 2", "English left untranslated: 2",
      "Check 2 Warnings", "Show Texts", "Translate 4"]);
    const named = (label: string) => one(row(), "ov-row-counts").findAll((el) => el.tagName === "button" && el.textContent.trim() === label)[0];
    assert.equal(named("Check 2 Warnings").getAttribute("aria-label"), "Show 2 doubtful texts in German in Problems");
    assert.equal(named("Translate 4").getAttribute("title"), "Translate 4 texts in German");
    // Causes sit side by side inside the language row, so they are quiet row buttons (style guide 5.2 rule 4), never links.
    const cause = one(row(), "ov-row-causes").findAll((el) => el.tagName === "button")[0];
    assert.ok(!cause.classList.contains("btn-link") && !cause.classList.contains("btn-primary"));
    const click = (label: string) => one(row(), "ov-row-counts").findAll((el) => el.tagName === "button" && el.textContent.trim() === label)[0].click();
    click("Damaged text: 2");
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "showProblems", args: { locale: "de", severity: "broken", kind: "garbage" } });
    // Translate hands over to Translate with this language (UI plan 4.6).
    click("Translate 4");
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "translateLanguage", args: { locale: "de" } });
    const fix = () => one(row(), "ov-row-fix").findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());
    assert.deepEqual(fix(), ["Finish German"]);
    // Finish for this language is the row's fix: the click only opens its Status row, narrowed to German.
    one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", { locale: "de" }] });
    l.tab({ ...base, approval: "ok_or_unknown", busy: true, only: {}, languages: [{ ...german, busy: true, running: true }] });
    assert.deepEqual(fix(), ["Finish German"], "the link writes nothing, so a run does not hold it");
    assert.match(one(row(), "ov-row-counts").textContent, /counts are from the last check/);
    // An outdated window: nothing on the home's row writes, so no Repair sentence is said there.
    const outdated = { text: "This window runs Saropa Translate 0.4.1; 0.4.2 is installed." };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, outdated, only: {}, languages: [german] });
    assert.equal(one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0].disabled, false);
    assert.doesNotMatch(one(row(), "ov-row-counts").textContent, /Repair returns after Reload Window/);
  });

  // W9 (UX redesign 7.2): Translate Only {language} on a row with texts to translate, by its one-click token.
  it("offers Translate Only on the closed row with what is left, sent by its token or as the op that asks", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 0, missing: 4, left: 4, running: false,
      level: "attention" as const, menu: ["export"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german], only: { de: { token: "tok:only:de" } },
      plan: { de: { texts: 6, missing: 4, changed: 2, broken: 0, model: null, modelLabel: "" } } });
    const row = () => byClass(l.panel, "ov-row")[0];
    assert.equal(one(row(), "ov-row-plan").textContent, "4 left");
    const only = one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0];
    // Owner report: the label is "Translate"; hover and a screen reader still name the language.
    assert.equal(only.textContent.trim(), "Translate");
    assert.equal(only.getAttribute("aria-label"), "Translate Only German");
    assert.equal(only.getAttribute("title"), "Translate Only German");
    // The count column carries its whole text as a tooltip, since a long model name is cut there.
    assert.equal(one(row(), "ov-row-plan").getAttribute("title"), "4 left");
    only.click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: TAB, confirmId: "tok:only:de" });
    // No token (the gear option asks first): the op opens the question; an out-of-date click's line sits under the row.
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german], only: { de: { note: "That click was out of date." } }, plan: {} });
    one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "translateOnly", args: { locale: "de" } });
    assert.match(row().textContent, /That click was out of date\./);
    assert.equal(one(row(), "ov-row-plan").textContent, "4 left", "what is left does not depend on the run's plan");
  });

  // Owner report (contacts: "i can't individually translate!"): a row with wrong translations showed only Fix in
  // Problems on the closed row. Translate Only {language} now stands beside it, and the opened line does not repeat it.
  it("a row with wrong and untranslated texts has Fix in Problems and Translate Only on the closed row", () => {
    const l = load();
    const base = state();
    const arabic = { ...base.languages.find((r) => r.locale === "de")!, broken: 134, warnings: 0, missing: 11764, running: false,
      menu: ["translate_missing", "show_problems"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [arabic], only: { de: { token: "tok:only:de" } }, plan: {} });
    const row = () => byClass(l.panel, "ov-row")[0];
    const fix = one(row(), "ov-row-fix").findAll((el) => el.tagName === "button");
    assert.deepEqual(fix.map((b) => b.textContent.trim()), ["Finish German", "Translate"]);
    fix[1].click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: TAB, confirmId: "tok:only:de" });
    one(row(), "ov-row-toggle").click();
    // Review fix: the visible word is the generic "Translate", which any button could carry; the button is
    // matched by its accessible name, as translate.screen.test.ts does with named().
    const onlyGerman = (scope: FakeElement) => scope.findAll((el) => el.tagName === "button"
      && el.getAttribute("aria-label") === "Translate Only German");
    assert.equal(onlyGerman(one(row(), "ov-row-counts")).length, 0, "not drawn again in the opened lines");
    assert.equal(onlyGerman(row()).length, 1, "drawn once, on the closed row");
  });

  // Review fix: the "not translated yet" line had no way to its texts; Show Texts opens them on Problems.
  it("the not-translated-yet line opens its texts on Problems", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 0, missing: 4, running: false,
      menu: ["translate_missing", "show_problems"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german] });
    const line = byClass(l.panel, "ov-row-line").find((li) => li.getAttribute("data-line") === "missing")!;
    line.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Show Texts")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "showProblems", args: { locale: "de", severity: "missing" } });
    // The closed row's own number opens all that is left of the language.
    byClass(l.panel, "ov-row-plan")[0].findAll((el) => el.tagName === "button" && / left$/.test(el.textContent))[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "showProblems", args: { locale: "de", next: "left" } });
  });

  // Review fix: with translation runs off, untranslated texts have no write; the line says translation is off,
  // never Allow Changes, the read-only sentence or "buttons return", whatever the approval or a run.
  it("with translation off, a row with only untranslated texts says so and nothing else", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 0, missing: 4, running: false,
      level: "neutral" as const, menu: ["show_problems"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    for (const extra of [{ approval: "needed", busy: false }, { approval: "read_only", busy: false }, { approval: "ok_or_unknown", busy: true }]) {
      l.tab({ ...base, ...extra, translation: false, languages: [german] } as OverviewState);
      const text = one(byClass(l.panel, "ov-row")[0], "ov-row-counts").textContent;
      assert.match(text, /Translation runs are off in this build/);
      assert.doesNotMatch(text, /Allow Changes|edit the translation file by hand|return when the current run ends/, JSON.stringify(extra));
    }
  });

  // UI plan 4.3a: adding a language is done on Setup > Languages, so a disk-only row's one fix is Change
  // Languages (it opens that page), whatever the approval.
  it("a disk-only language shows Change Languages alone, also while changes are not allowed", () => {
    const l = load();
    const base = state();
    const diskOnly = { locale: "pl", name: "Polish", total: 0, clean: 0, warnings: 0, broken: 0, missing: 0, fallback: 0, madeBy: null, rulesPending: 0, left: 0, byHand: 0, cleanPct: null,
      reasons: [], level: "attention" as const, listed: "disk_only" as const, review: null, bad: 0,
      menu: ["add_to_list"] as OverviewState["languages"][number]["menu"], off: {}, busy: false, running: false, result: null };
    for (const approval of ["needed", "read_only", "ok_or_unknown"]) {
      l.tab({ ...base, approval, busy: false, languages: [diskOnly] } as OverviewState);
      const row = byClass(l.panel, "ov-row")[0];
      const counts = one(row, "ov-row-counts");
      assert.deepEqual(counts.findAll((el) => el.tagName === "button").length, 0, approval);
      const buttons = one(row, "ov-row-fix").findAll((el) => el.tagName === "button");
      assert.deepEqual(buttons.map((b) => b.textContent.trim()), ["Change Languages"], approval);
      assert.doesNotMatch(counts.textContent, /edit the translation file by hand/, approval);
      buttons[0].click();
      assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "openLanguages", args: null }, approval);
    }
  });

  // Fix pinned (review): a "Not in project" row with doubtful texts showed Check and no Change Languages, so
  // nothing on the closed row cleared its status word. Check moves to the opened lines, drawn once.
  it("a disk-only language with doubtful texts has Change Languages first and Check once, in its lines", () => {
    const l = load();
    const base = state();
    const polish = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 2, missing: 4, running: false,
      level: "attention" as const, listed: "disk_only" as const,
      menu: ["translate_missing", "show_problems", "add_to_list"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    const texts = (scope: FakeElement) => scope.findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());
    const row = () => byClass(l.panel, "ov-row")[0];
    // With texts to translate, Translate follows; without, Change Languages stands alone.
    const cases: [number, string[]][] = [[4, ["Change Languages", "Translate 4"]], [0, ["Change Languages"]]];
    for (const [missing, expected] of cases) {
      l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [{ ...polish, missing }] });
      assert.equal(one(row(), "kit-status-word").textContent, "Not in project");
      assert.deepEqual(texts(one(row(), "ov-row-fix")), expected);
      assert.equal(texts(row()).filter((x) => x === "Check 2 Warnings").length, 1, "Check is drawn once");
      assert.equal(texts(one(row(), "ov-row-counts")).filter((x) => x === "Check 2 Warnings").length, 1, "in the opened lines");
    }
    one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "openLanguages", args: null });
  });

  // The finish card sits in a closed part and covers only nearly complete languages, so it never replaces the primary.
  // UI guide 7.11: a read-only project has nothing to press, so its rows are neutral and say what to do while closed.
  it("shows a read-only project's rows neutral with the edit-by-hand sentence on the closed row", () => {
    const l = load();
    const s = state({ review: passed("review", { approval: readOnlyOr(true) }) });
    assert.equal(s.level, "neutral");
    l.tab(s);
    const de = byClass(l.panel, "ov-row").find((r) => r.getAttribute("data-locale") === "de")!;
    const line = one(de, "ov-row-readonly");
    assert.ok(visible(line));
    assert.match(line.textContent, /edit the translation file by hand/);
    assert.ok(!visible(one(de, "ov-row-counts")), "the row is still closed");
    assert.equal(de.textContent.split("edit the translation file by hand").length - 1, 1, "said once per row");
    assert.ok(one(de, "kit-status").classList.contains("level-neutral"));
    assert.equal(one(de, "kit-status-word").textContent, "Needs repair");
    // A read-only row has no Fix in Problems: nothing there could be written either.
    assert.equal(one(de, "ov-row-fix").findAll((el) => el.tagName === "button").length, 0);
  });

  it("gives a row with only doubtful texts its fix on the closed row, once", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 2, missing: 0, running: false,
      level: "attention" as const, menu: ["show_problems"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german] });
    const row = byClass(l.panel, "ov-row")[0];
    assert.equal(one(row, "kit-status-word").textContent, "May be wrong");
    const all = row.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Check 2 Warnings");
    assert.equal(all.length, 1);
    one(row, "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "showProblems", args: { locale: "de", severity: "warning" } });
  });

  // Fix pinned (UI guide 7.11): a "May be wrong" row with untranslated texts offered only Translate, which does
  // not clear its warning. Check {n} comes first on the closed row, then Translate, and neither is drawn twice.
  it("a doubtful row with texts to translate has Check and then Translate on the closed row", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 2, missing: 4, running: false,
      level: "attention" as const, menu: ["translate_missing", "show_problems"] as OverviewState["languages"][number]["menu"],
      off: {}, reasons: [] };
    const row = () => byClass(l.panel, "ov-row")[0];
    const texts = (scope: FakeElement) => scope.findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());
    // Both translate paths: the home's Translate Only (state.only) and the table's own Translate {n}.
    const cases: [string, object][] = [["Translate", { only: { de: { token: "tok:only:de" } }, plan: {} }], ["Translate 4", {}]];
    for (const [label, extra] of cases) {
      l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german], ...extra } as OverviewState);
      assert.equal(one(row(), "kit-status-word").textContent, "May be wrong");
      assert.deepEqual(texts(one(row(), "ov-row-fix")), ["Check 2 Warnings", label]);
      assert.equal(texts(row()).filter((x) => x === "Check 2 Warnings").length, 1, label + ": Check is not repeated in the lines");
      assert.equal(texts(row()).filter((x) => x === label).length, 1, label + ": drawn once");
    }
    one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "showProblems", args: { locale: "de", severity: "warning" } });
    // With wrong texts too the status word is Needs repair: Fix is its button, and Check stays in the opened lines.
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, only: { de: { token: "tok:only:de" } }, plan: {},
      languages: [{ ...german, broken: 3, level: "problem" as const }] } as OverviewState);
    assert.equal(one(row(), "kit-status-word").textContent, "Needs repair");
    assert.deepEqual(texts(one(row(), "ov-row-fix")), ["Finish German", "Translate"]);
    assert.equal(texts(one(row(), "ov-row-counts")).filter((x) => x === "Check 2 Warnings").length, 1);
  });

  it("has Save to Project on the no-files screen; a named English file is neutral, unnamed ones warn", () => {
    const l = load();
    const unsaved = passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"),
      save_preview: { diff: [{ field: "locales", before: [], after: ["ko-KR"] }], refused: [] } });
    l.tab(state({ project: passed("project", fixture<ProjectCheck>("project-check.no-files.json")), projconf: unsaved }));
    assert.equal(byClass(l.panel, "ov-save").length, 1);
    // The builder Setup > Languages draws.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const parts = l.win.SaropaOverviewParts as Record<string, any>;
    const draw = (candidates: object[]) => parts.sourceChoice({ config: { candidates } }, { op: () => undefined }) as FakeElement;
    const uses = (card: FakeElement) => card.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Use This File").length;
    // Nothing names a file: a warning, and every file (the one in use too) has the button that settles it.
    const unnamed = draw([{ file: "a.arb", likely: true, reason: "languages" }, { file: "b.arb", likely: false }]);
    assert.equal(uses(unnamed), 2);
    assert.equal(byClass(unnamed, "ov-badge").length, 0);
    assert.ok(unnamed.textContent.includes("Two sets of English files were found"));
    assert.ok(!unnamed.textContent.includes("likely"));
    // The settings name it: no warning words, the other file sits in the expander with its button.
    const named = draw([{ file: "extension/l10n/bundle.l10n.json", likely: true, reason: "settings" },
      { file: "l10n/bundle.l10n.json", likely: false }]);
    assert.ok(named.textContent.includes("VS Code extension English file"));
    assert.ok(named.textContent.includes("the project settings name this file"));
    assert.ok(!named.textContent.includes("were found"));
    assert.equal(named.findAll((el) => el.tagName === "details").length, 1);
    assert.equal(uses(named), 1);
    assert.equal(parts.sourceUnnamed({ config: { candidates: [{ file: "a", likely: true, reason: "settings" }, { file: "b" }] } }), false);
  });

  it("sorts A to Z or by completeness, remembers the choice and keeps the row nodes", () => {
    const l = load();
    l.tab(state());
    const german = byClass(l.panel, "ov-row").find((r) => r.getAttribute("data-locale") === "de")!;
    const chip = l.panel.findAll((el) => el.classList.contains("kit-chip") && el.textContent.includes("Completeness"))[0];
    chip.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "sort", args: { by: "complete" } });
    l.tab(state({}, { sort: "complete" }));
    const rows = byClass(l.panel, "ov-row");
    assert.equal(rows[0].getAttribute("data-locale"), "de", "least complete first");
    assert.equal(rows[0], german, "the same node moved, not a new one");
    // A new panel with the remembered sort tells the extension once.
    const again = load();
    again.setSaved({ [TAB]: { sort: "complete" } });
    again.tab(state());
    assert.deepEqual(ops(again.posted).at(-1), { type: "op", tab: TAB, op: "sort", args: { by: "complete" } });
  });

  /** Four rows, one per case the filter tells apart; the names are out of completeness order on purpose. */
  function filterRows(): OverviewState["languages"] {
    const german = state().languages.find((r) => r.locale === "de")!;
    const row = (locale: string, name: string, over: object) => ({ ...german, locale, name, broken: 0, warnings: 0, missing: 0,
      running: false, listed: "both" as const, reasons: [], off: {}, ...over });
    return [
      row("de", "German", { broken: 3, level: "problem" as const, cleanPct: "90.0" }),
      row("fr", "French", { missing: 4, level: "attention" as const, cleanPct: "80.0" }),
      row("ja", "Japanese", { warnings: 2, level: "attention" as const, cleanPct: "95.0" }),
      row("ko", "Korean", { missing: 9, level: "attention" as const, cleanPct: "10.0" }),
    ] as OverviewState["languages"];
  }
  /** The filter's chips as "label count", in order. */
  const filterChips = (panel: FakeElement) => one(panel, "ov-filter").findAll((el) => el.classList.contains("kit-chip"));
  const chipTexts = (panel: FakeElement) => filterChips(panel).map((c) => one(c, "kit-chip-label").textContent + " " + one(c, "kit-count").textContent);
  const shownRows = (panel: FakeElement) => byClass(panel, "ov-row").filter(visible).map((r) => r.getAttribute("data-locale"));

  it("filters the rows by their status word, with a count on each choice", () => {
    const l = load();
    l.tab({ ...state(), languages: filterRows() });
    assert.deepEqual(chipTexts(l.panel), ["All 4", "Needs repair 1", "Needs translation 2"]);
    assert.deepEqual(shownRows(l.panel), ["de", "fr", "ja", "ko"]);
    assert.ok(!visible(one(l.panel, "ov-filter-empty")));
    // The click filters at once, before the extension answers, and is sent so the choice is kept.
    filterChips(l.panel)[1].click();
    assert.deepEqual(shownRows(l.panel), ["de"]);
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "statusFilter", args: { by: "problem" } });
    assert.equal(filterChips(l.panel)[1].getAttribute("aria-pressed"), "true");
    filterChips(l.panel)[2].click();
    assert.deepEqual(shownRows(l.panel), ["fr", "ko"]);
    // Every shown row carries the filter's own word.
    for (const row of byClass(l.panel, "ov-row").filter(visible)) {
      assert.equal(one(row, "kit-status-word").textContent, "Needs translation");
    }
    filterChips(l.panel)[0].click();
    assert.deepEqual(shownRows(l.panel), ["de", "fr", "ja", "ko"], "May be wrong shows under All only");
  });

  it("says plainly when the chosen status has no row, also after a run, and Show All brings the rows back", () => {
    const l = load();
    const rows = filterRows();
    l.tab({ ...state({}, { filter: "problem" }), languages: rows });
    assert.deepEqual(shownRows(l.panel), ["de"]);
    // A run fixed the last wrong text: the filter stays, its count is 0 and the line says why nothing is listed.
    l.tab({ ...state({}, { filter: "problem" }), languages: rows.slice(1) });
    assert.deepEqual(chipTexts(l.panel), ["All 3", "Needs repair 0", "Needs translation 2"]);
    assert.deepEqual(shownRows(l.panel), []);
    const empty = one(l.panel, "ov-filter-empty");
    assert.ok(visible(empty));
    assert.ok(empty.textContent.includes("No language needs repair."));
    assert.ok(!visible(one(l.panel, "ov-rows")));
    assert.equal(byClass(empty, "kit-status").length, 0, "information, not a warning");
    empty.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Show All")[0].click();
    assert.deepEqual(shownRows(l.panel), ["fr", "ja", "ko"]);
    assert.ok(!visible(empty));
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "statusFilter", args: { by: "all" } });
    // The other empty sentence.
    l.tab({ ...state({}, { filter: "untranslated" }), languages: [rows[0]] });
    assert.ok(one(l.panel, "ov-filter-empty").textContent.includes("No language needs translation."));
  });

  it("keeps a filtered-out row while it shows a result, a question or a run", () => {
    const rows = filterRows();
    // German's own action fixed its last wrong text: its status left the filter.
    const fixed = (over: object) => [{ ...rows[0], broken: 0, level: "ok" as const, ...over }, ...rows.slice(1)] as OverviewState["languages"];
    const shownWith = (over: object, more: object = {}) => {
      const l = load();
      l.tab({ ...state({}, { filter: "problem", ...more }), languages: fixed(over) });
      return shownRows(l.panel);
    };
    assert.deepEqual(shownWith({}), [], "nothing to say: the filter hides it");
    assert.deepEqual(shownWith({ result: { level: "ok", line: "1 safe fix written." } }), ["de"]);
    assert.deepEqual(shownWith({ busy: true }), ["de"]);
    assert.deepEqual(shownWith({ running: true }), ["de"]);
    const asking = load();
    asking.tab({ ...state({}, { filter: "problem", confirmFor: "lang:de" }), languages: fixed({}),
      confirm: { id: "c1", text: "Retranslate German?", action: "Retranslate" } });
    assert.deepEqual(shownRows(asking.panel), ["de"]);
  });

  it("keeps the filter with the sort, and a new panel tells the extension the remembered filter once", () => {
    const l = load();
    const rows = filterRows();
    l.tab({ ...state(), languages: rows });
    filterChips(l.panel)[2].click();
    // The extension answers with the rows sorted by completeness: the filter holds and the shown rows follow the order.
    l.tab({ ...state({}, { filter: "untranslated", sort: "complete" }), languages: [rows[3], rows[1], rows[0], rows[2]] });
    assert.deepEqual(shownRows(l.panel), ["ko", "fr"]);
    l.tab({ ...state({}, { filter: "untranslated" }), languages: rows });
    assert.deepEqual(shownRows(l.panel), ["fr", "ko"]);
    const again = load();
    again.setSaved({ [TAB]: { filter: "problem", sort: "complete" } });
    again.tab({ ...state(), languages: rows });
    assert.deepEqual(shownRows(again.panel), ["de"], "drawn filtered at once");
    assert.deepEqual(ops(again.posted).map((m) => [m.op, m.args]), [["sort", { by: "complete" }], ["statusFilter", { by: "problem" }]]);
  });

  it("shows the suggestion cards with their languages and counts, and a click sends the card", () => {
    const l = load();
    l.tab(state());
    const cards = byClass(l.panel, "ov-card");
    assert.deepEqual(cards.map((c) => c.getAttribute("data-card")), ["finish", "repairs", "cleanup"]);
    const repairs = cards[1];
    assert.deepEqual(byClass(repairs, "ov-card-lang").map((li) => li.textContent), ["German: 7 texts", "French: 1 text", "Japanese: 1 text"]);
    // Not counted yet: said plainly, with the one Finish link and no write of the card's own.
    assert.match(repairs.textContent, /are not counted yet/);
    assert.equal(buttonsNamed(repairs, "Write Safe Fixes").length, 0);
    buttonsNamed(repairs, "Finish")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", {}] });
  });

  it("puts the confirm bar next to what asked, and a running card says so", () => {
    const l = load();
    l.tab({ ...state({}, { confirmFor: "card:finish", busy: "card:repairs" }), confirm: { id: "c9", text: "Translate 48 missing texts?", action: "Translate 48 Texts" } });
    const finish = byClass(l.panel, "ov-card").find((c) => c.getAttribute("data-card") === "finish")!;
    const bar = one(finish, "kit-confirm");
    assert.ok(bar.textContent.includes("Translate 48 missing texts?"));
    const repairs = byClass(l.panel, "ov-card").find((c) => c.getAttribute("data-card") === "repairs")!;
    // Activity plan surface 10: no spinner line of its own; the card says it is busy to a screen reader.
    assert.equal(repairs.getAttribute("aria-busy"), "true");
    bar.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Translate 48 Texts")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: TAB, confirmId: "c9" });
  });

  it("shows a result line with Open Log beside its language, and closes it alone", () => {
    const l = load();
    l.tab(state({}, { results: { "lang:de": { level: "ok", line: "German: done.", ref: "ref-1" } } }));
    const de = byClass(l.panel, "ov-row").find((r) => r.getAttribute("data-locale") === "de")!;
    const line = one(de, "ov-result");
    assert.ok(line.textContent.includes("German: done."));
    line.findAll((el) => el.tagName === "button" && el.textContent.includes("Open Log"))[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "openRef", ref: "ref-1" });
    one(line, "is-icon").click();
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: TAB, op: "dismiss", args: { target: "lang:de" } });
  });

  // UI plan 4.3a: adding a language, the file choice and the project choices moved to Setup > Languages.
  it("draws no language add, file choice or project choices; those live on Setup > Languages", () => {
    const l = load();
    l.tab(state({}, {}, { config: { ...state().config!, unlisted: ["package.nls.json"] }, notes: null }));
    for (const gone of ["ov-add", "ov-unlisted", "ov-source", "ov-project-settings"]) {
      assert.equal(byClass(l.panel, gone).length, 0, gone);
    }
  });

  /** A project check whose settings notes say these manifest files are left out of the settings. */
  function leftOutNotes(files: string[]) {
    const notes = files.map((file) => ({ rule_id: "settings.manifest_not_listed", severity: "high",
      detail: `${file} is not in the settings.`, evidence: file, title: "The extension's manifest strings are not in the translation settings",
      fix: "Click Add to Settings on this card, then Save to Project, then translate." }));
    return passed("project", { ...fixture<ProjectCheck>("project-check.ok.json"), settings_notes: notes });
  }
  const addButtons = (root: FakeElement) => root.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Add to Settings");

  it("holds a file left out of the settings once: the notes card has it, the red Files block does not repeat it", () => {
    const l = load();
    const files = ["package.nls.json", "other/package.nls.json"];
    // The notes name both files: one card holds the list and the buttons; no second red block.
    l.tab(state({ project: leftOutNotes(files) }, {}, { config: { ...state().config!, unlisted: files } }));
    assert.equal(byClass(l.panel, "ov-unlisted").length, 0, "the Files block does not repeat the notes card");
    assert.equal(addButtons(l.panel).length, 2, "one Add to Settings per file, none doubled");
    // The Files block itself is drawn on Setup > Languages (UI plan 4.3a), never on Overview.
    l.tab(state({ project: leftOutNotes([files[0]]) }, {}, { config: { ...state().config!, unlisted: files } }));
    assert.equal(byClass(l.panel, "ov-unlisted").length, 0);
    assert.equal(addButtons(l.panel).length, 1, "the notes card's own file only");
    // The click names the notes card as the place of its outcome.
    addButtons(l.panel)[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "addResource", args: { file: files[0], target: "notes" } });
    // Once the file's note is gone, the outcome still shows under the notes.
    l.tab(state({}, {}, { notesResult: { level: "ok", line: "package.nls.json was added." } }));
    assert.ok(one(one(l.panel, "ov-notes"), "ov-result").textContent.includes("package.nls.json was added."));
  });

  it("opens a settings note's evidence at its line, says when its file is gone, and keeps an old note as text", () => {
    // Findings surfacing item 4: the place is a link when the tool named a file on disk.
    const base = { level: "attention" as const, detail: "Hard-coded address", ruleId: "engine.url", title: "Engine address", fix: "Change it." };
    const l = load();
    l.tab(state({}, {}, { notes: [
      { ...base, evidence: "scripts/engine.py:2", ref: "ref-note", gone: false },
      { ...base, evidence: "scripts/old.py:4", ref: null, gone: true },
      { ...base, evidence: "README.md", ref: null, gone: false },
    ] }));
    const link = l.panel.findAll((el) => el.tagName === "button" && el.textContent.includes("scripts/engine.py:2"))[0];
    assert.ok(link, "the evidence with a token is a link");
    link.click();
    assert.deepEqual(l.posted.at(-1), { type: "openRef", ref: "ref-note" });
    // The gone file and the old note are plain text; the gone one says why nothing opens.
    assert.equal(l.panel.findAll((el) => el.tagName === "button" && /old\.py|README/.test(el.textContent)).length, 0);
    assert.ok(l.panel.textContent.includes("This file is not there any more."));
    assert.equal(l.panel.textContent.split("This file is not there any more.").length, 2, "said once, for the gone file only");
  });

  it("offers Add All on the manifest card only with two files to add, asks inline, and shows the outcome in the card", () => {
    const l = load();
    const files = ["package.nls.json", "other/package.nls.json"];
    const allButtons = (root: FakeElement) => root.findAll((el) => el.tagName === "button" && el.textContent.trim().startsWith("Add All"));
    // One file: the per-file button is enough, no Add All.
    l.tab(state({ project: leftOutNotes([files[0]]) }, {}, { config: { ...state().config!, unlisted: [files[0]] } }));
    assert.equal(allButtons(l.panel).length, 0);
    // Two files: one button named for the act with the count; its click sends the op with no file list.
    const two = state({ project: leftOutNotes(files) }, {}, { config: { ...state().config!, unlisted: files } });
    l.tab(two);
    const card = one(l.panel, "ov-note-group");
    const all = allButtons(card);
    assert.equal(all.length, 1);
    assert.equal(all[0].textContent.trim(), "Add All 2 to Settings");
    all[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "addAllResources", args: null });
    // The question opens in the same card (inline, no dialog) and its button confirms.
    l.tab({ ...two, confirmFor: "notes", confirm: { id: "c5", text: "Add 2 extension text files to the settings?", action: "Add All 2 to Settings" } });
    const bar = one(one(l.panel, "ov-note-group"), "kit-confirm");
    assert.ok(bar.textContent.includes("Add 2 extension text files"));
    bar.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Add All 2 to Settings")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: TAB, confirmId: "c5" });
    // The outcome shows in the card, not elsewhere.
    l.tab({ ...two, notesResult: { level: "ok", line: "2 files were added to the settings." } });
    assert.ok(one(one(l.panel, "ov-note-group"), "ov-result").textContent.includes("2 files were added to the settings."));
    // Other kinds never get the button.
    l.tab(state({ project: passed("project", { ...fixture<ProjectCheck>("project-check.ok.json"), settings_notes: [
      { rule_id: "manifest.literal_string", severity: "medium", detail: "a", evidence: "package.json:1", fix: "Fix a.", title: "Literal" },
      { rule_id: "manifest.literal_string", severity: "medium", detail: "b", evidence: "package.json:2", fix: "Fix a.", title: "Literal" }] }) }));
    assert.equal(allButtons(l.panel).length, 0);
  });

  /** Two literal-text notes (one kind, one card) with the fix sentence the tool sends. */
  function literalNotes() {
    const notes = ["package.json:6", "package.json:7"].map((evidence) => ({ rule_id: "manifest.literal_string", severity: "medium",
      detail: `contributes.commands: literal text at ${evidence}`, evidence, title: "package.json holds literal text instead of a reference",
      fix: "In package.json, replace the literal text with a reference and add the text to package.nls.json." }));
    return passed("project", { ...fixture<ProjectCheck>("project-check.ok.json"), settings_notes: notes });
  }
  const buttonsNamed = (root: FakeElement, label: string) => root.findAll((el) => el.tagName === "button" && el.textContent.trim() === label);
  const plan = { digest: "d1", written: [], refused: [], skipped: [],
    keys: [{ file: "package.json", where: "w1", key: "command.open", text: "Open", line: 6, reused: false },
      { file: "package.json", where: "w2", key: "command.close", text: "Close", line: 7, reused: false }],
    changes: [{ file: "package.json", line: 6, before: '"title": "Open"', after: '"title": "%command.open%"' },
      { file: "package.json", line: 7, before: '"title": "Close"', after: '"title": "%command.close%"' },
      { file: "package.nls.json", line: 2, before: "", after: '"command.open": "Open"' },
      { file: "package.nls.json", line: 3, before: "", after: '"command.close": "Close"' }] };

  it("the literal-text card has one Fix Literal Text button, then shows the diff inline with a button named for the write", () => {
    const l = load();
    // Before the preview: the one button, named for the act; its click sends the op.
    l.tab(state({ project: literalNotes() }));
    let card = one(l.panel, "ov-note-group");
    const fix = buttonsNamed(card, "Fix Literal Text");
    assert.equal(fix.length, 1);
    fix[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "previewManifestText", args: null });
    // After it: the lines of both files, the count, the write button and Cancel, all in the same card (no dialog).
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan, result: null } }));
    card = one(l.panel, "ov-note-group");
    const text = card.textContent;
    assert.ok(text.includes("2 texts move into package.nls.json:"));
    assert.ok(text.includes('"title": "%command.open%"') && text.includes('"command.close": "Close"'), "both files' lines are shown");
    assert.ok(text.includes("package.nls.json, line 2"));
    assert.equal(buttonsNamed(card, "Fix Literal Text").length, 0, "the preview button gives way to the write button");
    const write = buttonsNamed(card, "Write Texts to Project");
    assert.equal(write.length, 1);
    write[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "writeManifestText", args: null });
    buttonsNamed(card, "Cancel")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "cancelManifestText", args: null });
    // The outcome opens in the same card.
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan: null, result: { level: "ok", line: "2 texts now point at package.nls.json." } } }));
    assert.ok(one(one(l.panel, "ov-note-group"), "ov-result").textContent.includes("2 texts now point at package.nls.json."));
  });

  it("a stale plan leaves one button named Preview Again in the card, beside the tool's sentence", () => {
    const l = load();
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan: null, stale: true,
      result: { level: "problem", line: "The package files changed since the preview. Preview again before writing." } } }));
    const card = one(l.panel, "ov-note-group");
    assert.equal(buttonsNamed(card, "Fix Literal Text").length, 0);
    const again = buttonsNamed(card, "Preview Again");
    assert.equal(again.length, 1);
    again[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "previewManifestText", args: null });
    assert.ok(card.textContent.includes("changed since the preview"));
  });

  it("a long line's fragments from the tool are drawn as given, not re-cut", () => {
    const l = load();
    const fragment = { digest: "d1", written: [], refused: [], skipped: [], keys: [plan.keys[0]],
      changes: [{ file: "package.json", line: 1, before: '…"command":"a.b","title":"Open","cat…', after: '…"command":"a.b","title":"%command.open%","cat…' }] };
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan: fragment, result: null } }));
    const text = one(l.panel, "ov-note-group").textContent;
    assert.ok(text.includes('…"command":"a.b","title":"Open","cat…'));
    assert.ok(text.includes('"title":"%command.open%"'));
  });

  it("a cut change has Show full text in its own row, which swaps in the complete text inline and back", () => {
    const l = load();
    const full = "Long text " + "w".repeat(400);
    const cut = { digest: "d1", written: [], refused: [], skipped: [], keys: [plan.keys[0]],
      changes: [{ file: "package.json", line: 1, before: "…" + "x".repeat(20) + "…", after: "…%command.open%…",
        full_before: '"title": "' + full + '"', full_after: '"title": "%command.open%"' },
      // A change nothing was cut from has no control and nothing extra.
      { file: "package.nls.json", line: 2, before: "", after: '"command.open": "Open"' }] };
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan: cut, result: null } }));
    let card = one(l.panel, "ov-note-group");
    assert.equal(buttonsNamed(card, "Show full text").length, 1, "only the cut change offers it");
    assert.ok(!card.textContent.includes(full), "the complete text is not drawn until asked for");
    buttonsNamed(card, "Show full text")[0].click();
    card = one(l.panel, "ov-note-group");
    assert.ok(card.textContent.includes(full), "the complete replaced text is shown in the card");
    assert.ok(!card.textContent.includes("x".repeat(20)), "the cut text gives way to it, not repeated beside it");
    assert.equal(buttonsNamed(card, "Show full text").length, 0);
    buttonsNamed(card, "Hide full text")[0].click();
    card = one(l.panel, "ov-note-group");
    assert.ok(!card.textContent.includes(full));
    assert.equal(buttonsNamed(card, "Show full text").length, 1);
  });

  it("the literal-text card never holds a warning without its fix: Allow Changes when held, a plain sentence when read-only", () => {
    const l = load();
    // Changes not allowed yet: Allow Changes stands where the write button would be, in the same card.
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan, result: null }, approval: "needed" }));
    let card = one(l.panel, "ov-note-group");
    assert.equal(buttonsNamed(card, "Write Texts to Project").length, 0);
    assert.equal(buttonsNamed(card, "Allow Changes").length, 1);
    // Read-only: nothing can be allowed, so no button, and the card says what to do by hand.
    l.tab(state({ project: literalNotes() }, {}, { manifestText: { plan, result: null }, approval: "read_only" }));
    card = one(l.panel, "ov-note-group");
    assert.equal(buttonsNamed(card, "Write Texts to Project").length, 0);
    assert.equal(buttonsNamed(card, "Allow Changes").length, 0);
    assert.ok(card.textContent.includes("make this edit by hand"));
    l.tab(state({ project: literalNotes() }, {}, { approval: "read_only" }));
    assert.equal(buttonsNamed(one(l.panel, "ov-note-group"), "Fix Literal Text").length, 0, "a button that could only be refused is not drawn");
    // Other kinds never get the fix button.
    l.tab(state({ project: leftOutNotes(["package.nls.json"]) }));
    assert.equal(buttonsNamed(l.panel, "Fix Literal Text").length, 0);
  });

  it("says why the notes are absent on the tool's own folder: one neutral line and Choose Project, nothing otherwise", () => {
    const l = load();
    const chooseButtons = (root: FakeElement) => root.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Choose Project");
    const line = "The settings check does not apply to the tool's own folder.";
    const hub = { ...fixture<ProjectCheck>("project-check.ok.json"), settings_notes: null, hub_repo: true };
    l.tab(state({ project: passed("project", hub) }, {}, { notes: null, hubRepo: true }));
    assert.equal(byClass(l.panel, "ov-notes").length, 0, "no notes card");
    assert.equal(l.panel.textContent.split(line).length - 1, 1, "the sentence appears once");
    const buttons = chooseButtons(l.panel);
    assert.equal(buttons.length, 1);
    buttons[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "command", command: "vscode.openFolder" });
    // No warning marker: the line sits in a neutral frame, never attention or problem.
    assert.equal(l.panel.findAll((el) => /\b(attention|problem)\b/.test(String(el.getAttribute("class") || "")) && el.textContent.includes(line)).length, 0);
    // Hidden notes without the hub case (gear option off): silent, as before.
    l.tab(state({}, {}, { notes: null, hubRepo: false }));
    assert.equal(chooseButtons(l.panel).length, 0);
    assert.ok(!l.panel.textContent.includes(line));
    // A normal project with notes: the notes card, no explanation line.
    l.tab(state());
    assert.equal(byClass(l.panel, "ov-notes").length, 1);
    assert.ok(!l.panel.textContent.includes(line));
  });

  it("shows the Save to Project bar only after a change", () => {
    const l = load();
    l.tab(state());
    assert.equal(byClass(l.panel, "ov-save").length, 0);
    l.tab(state({ projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"),
      save_preview: { diff: [{ field: "locales", before: [], after: ["ko-KR"] }], refused: [] } }) }));
    const bar = one(l.panel, "ov-save");
    assert.ok(bar.textContent.includes("1 change to the project's settings is not saved yet."));
    // The bar names the change in plain words, never only a count.
    assert.ok(/will be added\./.test(bar.textContent));
    bar.findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: TAB, op: "save", args: null });
    // The choice between two English file sets is on Setup > Languages now.
    assert.equal(byClass(l.panel, "ov-source").length, 0);
  });

  it("groups the settings notes of one kind into one card with its fix (no warning without its fix)", () => {
    const l = load();
    const fix = "In package.json, replace the literal text with a %key% reference.";
    // 64 near-identical notes of one kind, one note of another kind with no fix from an older tool.
    const many = Array.from({ length: 64 }, (_v, i) => ({ rule_id: "manifest.literal_string", severity: "medium",
      detail: `contributes.commands[${i}].category: literal text`, evidence: `package.json:${i + 1}`, fix, title: "Literal text in package.json" }));
    const old = { rule_id: "resx.default_empty_value", severity: "low", detail: "Empty default values.", evidence: "Site/Pages.resx" };
    l.tab(state({ project: passed("project", { ...fixture<ProjectCheck>("project-check.only-english.json"), settings_notes: [...many, old] }) }));
    const notes = one(l.panel, "ov-notes");
    // One card per kind, not 65 rows.
    assert.equal(byClass(notes, "ov-note-group").length, 2);
    // The kind's fix appears once, not once per note.
    assert.equal(byClass(notes, "ov-note-fix").filter((n) => n.textContent === fix).length, 1);
    // A note from a tool without fix sentences still gets a fix line.
    assert.equal(byClass(notes, "ov-note-fix").length, 2);
    assert.ok(byClass(notes, "ov-note-fix").every((n) => n.textContent.length > 0));
    // Style guide 7.20: no sentence sends the person to the refresh icon.
    assert.ok(!notes.textContent.includes("refresh icon"));
  });

  it("draws the chart of progress over time with language names", () => {
    const l = load();
    l.tab(state());
    const holder = one(l.panel, "ov-progress");
    assert.ok(byClass(holder, "progress-chart").length === 1, "the line chart");
    assert.equal(byClass(holder, "progress-donut").length, 0, "only the line chart on Overview");
    assert.ok(byClass(holder, "progress-key").some((k) => k.textContent === "German"));
    const chart = one(holder, "progress-chart");
    // The same history again does not redraw (the line draws in once per change).
    l.tab(state());
    assert.equal(one(holder, "progress-chart"), chart);
  });
});

/** A project-choices view with the two lists and one ambiguous language; `over` replaces parts. */
function settingsView(over: Record<string, unknown> = {}): OverviewState["projectSettings"] {
  const row = (id: string, items: unknown, outcome: unknown = null) => ({ id, label: id, about: "about " + id, outcome, items });
  return {
    title: "Project choices", about: "About the choices", copyHeld: false,
    varieties: row("D9", [{ locale: "fr", name: "French", chosen: [], choices: ["French (France)", "French (Canada)"], custom: null }]),
    variants: null, keepKeys: row("D10", []), phrases: row("D11", []), runLocales: null, ...over,
  } as unknown as OverviewState["projectSettings"];
}

/** The paste box and buttons of one list (D10 is the first list on the card, D11 the second). */
function listParts(panel: FakeElement, which: 0 | 1) {
  const box = byClass(panel, "set-paste")[which];
  const row = box.parentNode as FakeElement;
  const button = (label: string) => row.findAll((el) => el.tagName === "button" && el.textContent.trim() === label)[0];
  return { box, add: button("Add Entries"), importer: button("Import from File…"), file: row.findAll((el) => el.tagName === "input")[0] };
}

/** Type into a paste box the way a user does (value, then the input event the draft listens to). */
function type(box: FakeElement, text: string): void {
  box.value = text;
  box.dispatch("input");
}

/** Confirm the import preview of a list: its first button is Add (the second is Cancel). */
function confirmPreview(panel: FakeElement, which: 0 | 1): void {
  const row = (byClass(panel, "set-paste")[which].parentNode as FakeElement).parentNode as FakeElement;
  const preview = byClass(row, "ov-import-preview")[0];
  assert.ok(!preview.hidden, "the preview is open");
  // Add and Cancel are the last two buttons (a Show more link may come before them).
  const buttons = preview.findAll((el) => el.tagName === "button");
  buttons[buttons.length - 2].click();
}

/**
 * Draw the project choices the way Setup > Languages does: Overview's shared builder
 * (SaropaOverviewParts.projectSettingsContent), after Overview's own update so each list's unsent text is
 * keyed by the state's project. Its ops are recorded as Overview's, as the Languages page sends them.
 */
function choices(l: ReturnType<typeof load>, st: OverviewState): void {
  l.tab(st);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const parts = l.win.SaropaOverviewParts as Record<string, any>;
  const ctx = { op: (op: string, args: unknown) => { l.posted.push(JSON.parse(JSON.stringify({ type: "op", tab: TAB, op, args: args ?? null }))); },
    openRef: () => undefined, confirm: () => undefined };
  let holder = byClass(l.panel, "test-choices")[0];
  if (!holder) {
    holder = l.win.document.createElement("div");
    holder.classList.add("test-choices");
    l.panel.appendChild(holder);
  }
  holder.replaceChildren(...parts.projectSettingsContent(st.projectSettings, ctx, st).filter(Boolean));
}

/** The last projectSetting op the screen posted. */
const lastSetting = (posted: Record<string, unknown>[]) => ops(posted).filter((m) => m.op === "projectSetting").at(-1)?.args;

describe("project language lists (drawn on Setup > Languages by Overview's builder)", () => {
  it("keeps a comma inside one phrase (D11) but splits a comma list of texts (D10)", () => {
    const l = load();
    choices(l, state({}, {}, { projectSettings: settingsView() }));
    type(listParts(l.panel, 1).box, "Dear Sir, thank you");
    listParts(l.panel, 1).add.click();
    assert.deepEqual(lastSetting(l.posted), { id: "D11", add: "Dear Sir, thank you" });
    type(listParts(l.panel, 0).box, "colour,color");
    listParts(l.panel, 0).add.click();
    confirmPreview(l.panel, 0);
    assert.deepEqual(lastSetting(l.posted), { id: "D10", addMany: "colour,color" });
    // A phrase list needs line breaks.
    type(listParts(l.panel, 1).box, "Labor Day\nDear Sir, thank you");
    listParts(l.panel, 1).add.click();
    confirmPreview(l.panel, 1);
    assert.deepEqual(lastSetting(l.posted), { id: "D11", addMany: "Labor Day\nDear Sir, thank you" });
  });

  it("keeps the draft after a refused paste and never clears it on a later chip removal", () => {
    const l = load();
    const refused = { phase: "refused", level: "problem", line: "Not saved.", logRef: null };
    choices(l, state({}, {}, { projectSettings: settingsView() }));
    type(listParts(l.panel, 1).box, "Labor Day\nMay Day");
    listParts(l.panel, 1).add.click();
    confirmPreview(l.panel, 1);
    choices(l, state({}, {}, { projectSettings: settingsView({ phrases: { id: "D11", label: "D11", about: "a", items: ["Easter"], outcome: refused } }) }));
    assert.equal(listParts(l.panel, 1).box.value, "Labor Day\nMay Day");
    // The refusal settled the send: a later save in the row (removing a chip) must not wipe the draft.
    const saved = { phase: "saved", level: "ok", line: null, logRef: null };
    choices(l, state({}, {}, { projectSettings: settingsView({ phrases: { id: "D11", label: "D11", about: "a", items: [], outcome: saved } }) }));
    assert.equal(listParts(l.panel, 1).box.value, "Labor Day\nMay Day");
    // An accepted paste does clear it.
    listParts(l.panel, 1).add.click();
    confirmPreview(l.panel, 1);
    choices(l, state({}, {}, { projectSettings: settingsView({ phrases: { id: "D11", label: "D11", about: "a", items: ["Labor Day"], outcome: { ...saved, line: "x" } } }) }));
    assert.equal(listParts(l.panel, 1).box.value, "");
  });

  it("imports a .csv of texts as separate entries and a .csv of phrases one phrase per line", () => {
    const l = load();
    choices(l, state({}, {}, { projectSettings: settingsView() }));
    const pick = (which: 0 | 1, file: Record<string, unknown>) => {
      const f = listParts(l.panel, which).file as unknown as Record<string, unknown>;
      f.files = [file];
      (listParts(l.panel, which).file).dispatch("change");
    };
    pick(0, { name: "keys.CSV", text: 'colour,color\r\n"flavour", flavor\n' });
    confirmPreview(l.panel, 0);
    assert.deepEqual(lastSetting(l.posted), { id: "D10", addMany: "colour\ncolor\nflavour\nflavor" });
    pick(1, { name: "phrases.csv", text: "Dear Sir, thank you\nLabor Day\n" });
    confirmPreview(l.panel, 1);
    assert.deepEqual(lastSetting(l.posted), { id: "D11", addMany: "Dear Sir, thank you\nLabor Day\n" });
    // A .txt keeps its text as it is.
    pick(0, { name: "keys.txt", text: "a,b\nc" });
    confirmPreview(l.panel, 0);
    assert.deepEqual(lastSetting(l.posted), { id: "D10", addMany: "a,b\nc" });
    // A one-line phrase file is one phrase, added without a list.
    pick(1, { name: "one.csv", text: "Dear Sir, thank you\n" });
    assert.deepEqual(lastSetting(l.posted), { id: "D11", add: "Dear Sir, thank you" });
    // An unreadable file says so and sends nothing.
    const before = ops(l.posted).length;
    pick(0, { name: "bad.csv", fail: true });
    assert.equal(ops(l.posted).length, before);
    assert.ok(l.panel.textContent.includes("The file could not be read"));
  });

  it("parses imports with the pure function", () => {
    const win = load().win;
    const parse = win.SaropaOverviewImport as (id: string, name: string, text: string) => string;
    assert.equal(parse("D10", "a.csv", "x,y\n\n,z,"), "x\ny\nz");
    assert.equal(parse("D11", "a.csv", "x, y"), "x, y");
    assert.equal(parse("D10", "a.txt", "x,y"), "x,y");
  });

  it("shows a hand-edited language name as a custom value with Replace with Tick Boxes, ticks read-only", () => {
    const l = load();
    const custom = settingsView({ varieties: { id: "D9", label: "D9", about: "a", outcome: null,
      items: [{ locale: "fr", name: "French", chosen: [], choices: ["French (France)", "French (Canada)"], custom: "Swiss French" }] } });
    choices(l, state({}, {}, { projectSettings: custom }));
    assert.ok(l.panel.textContent.includes("Custom value: Swiss French"));
    const ticks = l.panel.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "checkbox");
    assert.ok(ticks.length >= 2 && ticks.every((c) => c.disabled), "ticks are read-only while a custom name stands");
    const fix = l.panel.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Replace with Tick Boxes")[0];
    assert.ok(fix, "the custom line carries its fix");
    fix.click();
    assert.deepEqual(lastSetting(l.posted), { id: "D9", locale: "fr", replace: true });
  });

  it("drops an unsent paste when another project opens, and keeps it per project otherwise", () => {
    const l = load();
    choices(l, state({}, {}, { projectSettings: settingsView() }));
    type(listParts(l.panel, 0).box, "unsent");
    // Same project, a redraw: kept.
    choices(l, state({}, {}, { projectSettings: settingsView({ keepKeys: { id: "D10", label: "D10", about: "a", items: ["x"], outcome: null } }) }));
    assert.equal(listParts(l.panel, 0).box.value, "unsent");
    // Another project with the same settings view: empty.
    choices(l, state({}, {}, { projectSettings: settingsView(), project: { name: "other_app", kind: "flutter" } }));
    assert.equal(listParts(l.panel, 0).box.value, "");
  });
});

describe("overview files", () => {
  it("every overview string the script uses is in its catalog", () => {
    const keys = Object.keys(JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "overview.en.json"), "utf8")));
    const script = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", "overview.js"), "utf8");
    for (const m of script.matchAll(/"(overview\.[A-Za-z0-9_.]+)"/g)) {
      const key = m[1];
      // A key ending in a dot is completed at run time (a menu item, a card, a level).
      const ok = key.endsWith(".") ? keys.some((k) => k.startsWith(key)) : keys.includes(key) || keys.includes(key + ".other");
      assert.ok(ok, key);
    }
    for (const item of ["translate_missing", "repair", "retranslate_broken", "cleanup_bad", "review_waiting", "show_problems", "export",
      "change_languages"]) {
      assert.ok(keys.includes("overview.menu." + item), item);
    }
    for (const dead of ["overview.row.counts", "overview.row.clean", "overview.headline.counts"]) {
      assert.ok(!keys.includes(dead), dead + " was replaced by overview.count.*");
    }
    assert.ok(!JSON.stringify(JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "overview.en.json"), "utf8")))
      .includes("bar at the top"), "progress is in the card, not a bar elsewhere");
    for (const level of ["ok", "attention", "problem"]) {
      assert.ok(keys.includes("overview.row.word." + level), level);
    }
  });

  it("screens.html loads the chart script and its styles", () => {
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    assert.ok(html.includes('<script src="js/progress.js"></script>'));
    assert.ok(html.includes('<link rel="stylesheet" href="css/progress.css">'));
  });

  // Review fixes for the language table: a fixed 14em fix column let two buttons cover the "..." menu, and
  // a 940px viewport switch scrolled sideways under a larger font. The rendered layout is unverified here;
  // this pins the rules that prevent both.
  it("the language rows share one column template sized by content, and wrap by a container query", () => {
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "tabs", "overview.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    const rule = (selector: string) => {
      const at = css.indexOf(selector + " {");
      assert.ok(at >= 0, selector);
      return css.slice(at, css.indexOf("}", at));
    };
    // The fix column is sized by its widest row's buttons and is the last column: the "..." menu moved into the opened row.
    assert.match(rule(".ov-rows"), /\[fix\] max-content;/);
    assert.match(rule(".ov-row"), /grid-template-columns: subgrid/);
    assert.match(rule(".ov-row-main"), /grid-template-columns: subgrid/);
    // The switch follows the list's width in em, not the viewport's in px.
    assert.match(css, /\.ov-languages \{ container: ov-languages \/ inline-size; \}/);
    assert.match(css, /@container ov-languages \(max-width: \d+em\)/);
    assert.ok(!/@media \(max-width: 940px\)/.test(css));
  });
});

describe("project choices: a refused change puts the control back", () => {
  /** The switch, tick or list with this accessible name inside the drawn choices. */
  const named = (l: ReturnType<typeof load>, label: string) =>
    l.panel.findAll((el) => el.getAttribute("aria-label") === label)[0];

  it("a switch the tool left unchanged flips back, is enabled for a retry and says nothing changed in the card", () => {
    const l = load();
    const view = settingsView({ variants: { id: "D8", label: "Variants", about: "a", outcome: null, on: false } });
    choices(l, state({}, {}, { projectSettings: view }));
    const sw = named(l, "Variants");
    sw.click();
    // The click shows the new value at once and waits for the answer.
    assert.equal(sw.getAttribute("aria-checked"), "true");
    assert.equal(sw.disabled, true);
    assert.deepEqual(lastSetting(l.posted), { id: "D8", on: true });
    // The host answers with the same state (a refusal changes nothing).
    l.tab(state({}, {}, { projectSettings: view }));
    assert.equal(sw.getAttribute("aria-checked"), "false", "back to the saved value");
    assert.equal(sw.disabled, false, "enabled for a retry");
    assert.ok(l.panel.textContent.includes("Nothing was changed"), "the card says so");
  });

  it("a tick the tool left unchanged is unticked again and can be ticked again", () => {
    const l = load();
    const view = settingsView();
    choices(l, state({}, {}, { projectSettings: view }));
    const tick = l.panel.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "checkbox")[0];
    tick.checked = true;
    tick.dispatch("change");
    assert.deepEqual(lastSetting(l.posted), { id: "D9", locale: "fr", value: "French (France)", on: true });
    l.tab(state({}, {}, { projectSettings: view }));
    assert.equal(tick.checked, false, "back to the saved tick");
    assert.equal(tick.disabled, false);
    assert.ok(l.panel.textContent.includes("Nothing was changed"));
  });
});
