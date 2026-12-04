/*
 * Audit > Overview's screen (dashboard/js/screens/tabs/overview.js) in the fake DOM, fed with the state
 * the real controller builds from the contract fixtures: the headline and its one primary button, the
 * language rows with flag, status and menu, sorting, the suggestion cards, the inline confirm next to
 * what asked, the cards that replace the result, and the chart of progress over time.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, OverviewHistory, PrereqData, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { GEAR_OPTIONS } from "../../src/screens/protocol";
import { TabContext } from "../../src/screens/tab";
import { OverviewState, overviewState } from "../../src/screens/tabs/overview";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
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
    t, tab: "overview", project: { name: "my_app", folder: FOLDER }, dev: false, translation: true,
    option: (k: string) => !!GEAR_OPTIONS[k], check: (k: CheckKind) => checks[k] || null, ref: (f: string) => "ref:" + f, memory,
  } as unknown as TabContext;
  return { ...overviewState(ctx), ...extra };
}

/** The scripts screens.html loads, in its order. */
function screenScripts(): string[] {
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  return Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
}

/** A loaded Audit screen on the Overview tab. */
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
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const kit = win.SaropaKit as Record<string, any>;
  kit.setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "overview", dev, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: "overview", label: "Overview", count: null }, { id: "problems", label: "Problems", count: 9 }, { id: "reports", label: "Reports", count: null }],
    frame: { project: { name: "my_app", folder: FOLDER }, checkedAt: null, rechecking: { label: "Reading German", done: 1, total: 8 }, run: null, tabs: [] } });
  let version = 0;
  const panel = screen.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "overview")[0];
  return {
    win, posted, panel, setSaved: (s: unknown) => { saved = s; },
    tab: (s: unknown) => send({ type: "tab", tab: "overview", version: ++version, state: s }),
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

describe("overview screen", () => {
  it("shows a skeleton in the page's shape with what is being read before the first result", () => {
    const l = load();
    // One skeleton only (the kit's generic one is replaced), shaped as the headline, rows and chart.
    assert.equal(byClass(l.panel, "kit-skeleton").length, 1);
    assert.ok(one(l.panel, "kit-skeleton").classList.contains("ov-skel"));
    assert.equal(byClass(l.panel, "ov-skel-row").length, 6);
    // The chart is a closed part below the rows (UI plan 4.6), so the skeleton has no plot.
    assert.equal(byClass(l.panel, "ov-skel-plot").length, 0);
    assert.equal(one(l.panel, "kit-first-text").textContent, "Checking for the first time: Reading German (1 of 8)");
    l.tab(state({ project: undefined as unknown as CheckResult }));
    assert.ok(byClass(l.panel, "kit-skeleton").length > 0, "still no result: still the skeleton");
  });

  // Changes not allowed: Allow Changes is the one primary action and no write is offered. On a read-only
  // project there is nothing to allow, so the headline link to Problems keeps its place.
  // Plan 5.1 (item 4): the approval line left the headline; Allow Changes sits only in the cards it blocks.
  it("offers Allow Changes only in the held cards while the project may not be written, never in the headline", () => {
    for (const exportFolder of [path.join(FOLDER, "reports"), path.resolve("tool_reports")]) {
      const readOnly = !exportFolder.startsWith(FOLDER);
      const l = load();
      l.tab(state({ review: passed("review", { approval: { approved: false, name: "my_app" }, exportFolder }) }));
      const primaries = l.panel.findAll((el) => el.classList.contains("btn-primary") && visible(el));
      // The headline's button only opens a tab, so the approval never takes its primary place.
      assert.deepEqual(primaries.map((b) => b.textContent.trim()), ["Fix 9 Wrong Translations in Problems"]);
      assert.equal(one(l.panel, "ov-head").findAll((el) => el.classList.contains("kit-approval")).length, 0);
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

  // UI guide 7.11: the Save bar and the settings section are yellow while changes are not allowed; each
  // carries Allow Changes itself (read-only: neutral with the reason, no button).
  it("gives the Save bar and the held settings their own Allow Changes, neutral when read-only", () => {
    for (const exportFolder of [path.join(FOLDER, "reports"), path.resolve("tool_reports")]) {
      const readOnly = !exportFolder.startsWith(FOLDER);
      const l = load();
      l.tab(state({ review: passed("review", { approval: { approved: false, name: "my_app" }, exportFolder }),
        projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"),
          save_preview: { diff: [{ field: "locales", before: [], after: ["ko-KR"] }], refused: [] } }) }));
      const bar = one(l.panel, "ov-save");
      assert.deepEqual(bar.findAll((el) => el.tagName === "button").map((b) => b.textContent.trim()), readOnly ? [] : ["Allow Changes"]);
      assert.equal(bar.classList.contains("level-neutral"), readOnly);
      assert.equal(bar.classList.contains("level-attention"), !readOnly);
      assert.equal(/cannot be saved/.test(bar.textContent), readOnly);
    }
  });

  // UI guide 7.11: warnings only used to leave the yellow headline with the commit check, which clears nothing.
  it("offers the warnings themselves on a yellow headline with only warnings", () => {
    const l = load();
    l.tab({ ...state(), level: "attention", primary: { kind: "show_warnings", count: 4 } });
    const primaries = l.panel.findAll((el) => el.classList.contains("btn-primary") && visible(el));
    assert.equal(primaries[0].textContent.trim(), "Check 4 Doubtful Texts in Problems");
  });

  it("draws the headline with its status, counts, change note and exactly one primary button", () => {
    const l = load();
    l.tab(state());
    const head = one(l.panel, "ov-head");
    // Plan 5.7: broken texts make the title the critical fact, with what it costs; the count is not repeated below.
    assert.equal(one(head, "ov-head-title").textContent, "9 broken texts in 3 languages");
    assert.equal(one(head, "ov-head-cost").textContent, "The app shows them wrongly or cannot build them.");
    assert.ok(head.classList.contains("level-problem"));
    assert.equal(one(head, "ov-head-counts").textContent, "May be wrong: 4 · Not translated yet: 48");
    // The language count is a text link to Setup > Languages (UI plan 4.3a).
    const scope = one(head, "ov-head-scope");
    assert.match(scope.textContent, /8 languages.*1,380 texts each/);
    const link = scope.findAll((el) => el.tagName === "button")[0];
    assert.ok(link.classList.contains("btn-link"));
    link.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "openLanguages", args: null });
    assert.match(one(head, "ov-change-item").textContent, /^German since .+: 2 new problems, 4 missing texts filled$/);
    const primaries = l.panel.findAll((el) => el.classList.contains("btn-primary") && visible(el));
    assert.equal(primaries.length, 1);
    assert.equal(primaries[0].textContent.trim(), "Fix 9 Wrong Translations in Problems");
    primaries[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "primary", args: null });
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "showProblems",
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
    // Remove Language moved to Setup > Languages; Change Languages links there (UI plan 4.3a).
    assert.deepEqual(items, ["Translate Missing Texts", "Write Safe Fixes", "Retranslate Wrong Translations", "Remove All Bad Translations",
      "Review Waiting Texts", "Open Problems", "Export Report", "Change Languages"]);
    l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem")[1].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "menu", args: { locale: "de", item: "repair" } });
    one(de, "kit-menu-button").click();
    l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").at(-1)!.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "openLanguages", args: null });
    // A clean language offers only what applies to it.
    const it_ = rows[3];
    one(it_, "kit-menu-button").click();
    const itItems = l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").map((el) => el.textContent);
    assert.deepEqual(itItems, ["Translate Missing Texts", "Open Problems", "Export Report", "Change Languages"]);
  });

  // Owner report: "Broken texts" said nothing. The row names what is wrong by cause, opens those texts
  // and carries the fix; during a run it says the counts are from the last check and offers no write.
  it("names a row's wrong texts by cause, opens them and offers the repair, but not during a run", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 3, warnings: 2, missing: 4, running: false,
      menu: ["translate_missing", "repair", "show_problems"] as OverviewState["languages"][number]["menu"], off: {},
      reasons: [{ severity: "broken" as const, kind: "placeholder_changed" as const, count: 2 },
        { severity: "broken" as const, kind: "garbage" as const, count: 2 },
        { severity: "warning" as const, kind: "english_left" as const, count: 2 }] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german] });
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
    // The fix is not repeated in the lines; "Review" belongs to the Review tab, so the doubtful texts are "Show".
    assert.deepEqual(labels(), ["Placeholder changed: 2", "Damaged text: 2", "English left untranslated: 2",
      "Show 2 Doubtful Texts", "Show Texts", "Translate 4 Texts"]);
    // Causes are plain text links, not bordered buttons (UI plan 4.6).
    const cause = one(row(), "ov-row-causes").findAll((el) => el.tagName === "button")[0];
    assert.ok(cause.classList.contains("btn-link"));
    const click = (label: string) => one(row(), "ov-row-counts").findAll((el) => el.tagName === "button" && el.textContent.trim() === label)[0].click();
    click("Damaged text: 2");
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "showProblems", args: { locale: "de", severity: "broken", kind: "garbage" } });
    // Translate hands over to Translate with this language (UI plan 4.6).
    click("Translate 4 Texts");
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "translateLanguage", args: { locale: "de" } });
    const fix = () => one(row(), "ov-row-fix").findAll((el) => el.tagName === "button").map((b) => b.textContent.trim());
    assert.deepEqual(fix(), ["Repair 3 Texts"]);
    one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "repairLanguage", args: { locale: "de" } });
    l.tab({ ...base, approval: "ok_or_unknown", busy: true, languages: [{ ...german, busy: true, running: true }] });
    assert.deepEqual(fix(), [], "no write during a run");
    assert.match(one(row(), "ov-row-counts").textContent, /counts are from the last check/);
    // An outdated window: Repair stays on the row, off, with the reason; the header's Reload Window clears it.
    const outdated = { text: "This window runs Saropa Translate 0.4.1; 0.4.2 is installed." };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, outdated, languages: [german] });
    const repair = one(row(), "ov-row-fix").findAll((el) => el.tagName === "button")[0];
    assert.equal(repair.textContent.trim(), "Repair 3 Texts");
    assert.equal(repair.disabled, true);
    assert.equal(repair.getAttribute("title"), outdated.text);
    assert.match(one(row(), "ov-row-counts").textContent, /Repair returns after Reload Window/);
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "showProblems", args: { locale: "de", severity: "missing" } });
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
    const diskOnly = { locale: "pl", name: "Polish", total: 0, clean: 0, warnings: 0, broken: 0, missing: 0, fallback: 0, cleanPct: null,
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
      assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "openLanguages", args: null }, approval);
    }
  });

  // The finish card sits in a closed part and covers only nearly complete languages, so it never replaces the primary.
  it("keeps the headline translate button beside the finish card, gray while a question is open", () => {
    const l = load();
    const base = state();
    l.tab({ ...base, primary: { kind: "translate_missing", count: 12 } });
    const finish = byClass(l.panel, "ov-card").find((c) => c.getAttribute("data-card") === "finish")!;
    assert.ok(finish.textContent.includes("Few texts left"));
    assert.ok(!finish.textContent.includes("Almost"));
    assert.ok(finish.findAll((el) => el.tagName === "button").some((b) => /^Open Translate: [\d,]+ Texts?$/.test(b.textContent.trim())));
    const head = () => one(l.panel, "ov-head-action").findAll((el) => el.tagName === "button")[0];
    assert.equal(head().textContent.trim(), "Translate 12 Missing Texts");
    assert.ok(head().classList.contains("btn-primary"));
    // An open question's own button is the one blue button.
    l.tab({ ...base, primary: { kind: "translate_missing", count: 12 }, confirmFor: "card:cleanup",
      confirm: { id: "c1", text: "Remove them?", action: "Remove 2 Bad Translations" } });
    assert.ok(!head().classList.contains("btn-primary"));
  });

  // UI guide 7.11: a read-only project has nothing to press, so its rows are neutral and say what to do while closed.
  it("shows a read-only project's rows neutral with the edit-by-hand sentence on the closed row", () => {
    const l = load();
    const s = state({ review: passed("review", { approval: { approved: false, name: "my_app" }, exportFolder: path.resolve("tool_reports") }) });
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
    assert.ok(one(l.panel, "ov-head").classList.contains("level-neutral"));
  });

  it("gives a row with only doubtful texts its fix on the closed row, once", () => {
    const l = load();
    const base = state();
    const german = { ...base.languages.find((r) => r.locale === "de")!, broken: 0, warnings: 2, missing: 0, running: false,
      level: "attention" as const, menu: ["show_problems"] as OverviewState["languages"][number]["menu"], off: {}, reasons: [] };
    l.tab({ ...base, approval: "ok_or_unknown", busy: false, languages: [german] });
    const row = byClass(l.panel, "ov-row")[0];
    assert.equal(one(row, "kit-status-word").textContent, "May be wrong");
    const all = row.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Show 2 Doubtful Texts");
    assert.equal(all.length, 1);
    one(row, "ov-row-fix").findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "showProblems", args: { locale: "de", severity: "warning" } });
  });

  it("offers Check Again on the failure card, which sends the header's refresh", () => {
    const l = load();
    l.tab(state({ project: { kind: "project", at: "x", ok: false, data: null, lastGood: null,
      error: { line: "A translation file cannot be read." } } }));
    one(l.panel, "kit-failure").findAll((el) => el.tagName === "button" && el.textContent.trim() === "Check Again")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "refresh" });
  });

  it("has Save to Project on the no-files screen, and Use This File on both English file sets", () => {
    const l = load();
    const unsaved = passed("projconf", { ...fixture<ProjectConfig>("project-config.unsaved.json"),
      save_preview: { diff: [{ field: "locales", before: [], after: ["ko-KR"] }], refused: [] } });
    l.tab(state({ project: passed("project", fixture<ProjectCheck>("project-check.no-files.json")), projconf: unsaved }));
    assert.equal(byClass(l.panel, "ov-save").length, 1);
    // The builder Setup > Languages draws.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const parts = l.win.SaropaOverviewParts as Record<string, any>;
    const card = parts.sourceChoice({ config: { candidates: [{ file: "a.arb", likely: true }, { file: "b.arb", likely: false }] } },
      { op: () => undefined }) as FakeElement;
    assert.equal(card.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Use This File").length, 2);
    assert.equal(byClass(card, "ov-badge").length, 0);
    assert.ok(card.textContent.includes("In use"));
  });

  it("sorts A to Z or by completeness, remembers the choice and keeps the row nodes", () => {
    const l = load();
    l.tab(state());
    const german = byClass(l.panel, "ov-row").find((r) => r.getAttribute("data-locale") === "de")!;
    const chip = l.panel.findAll((el) => el.classList.contains("kit-chip") && el.textContent.includes("Completeness"))[0];
    chip.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "sort", args: { by: "complete" } });
    l.tab(state({}, { sort: "complete" }));
    const rows = byClass(l.panel, "ov-row");
    assert.equal(rows[0].getAttribute("data-locale"), "de", "least complete first");
    assert.equal(rows[0], german, "the same node moved, not a new one");
    // A new panel with the remembered sort tells the extension once.
    const again = load();
    again.setSaved({ overview: { sort: "complete" } });
    again.tab(state());
    assert.deepEqual(ops(again.posted).at(-1), { type: "op", tab: "overview", op: "sort", args: { by: "complete" } });
  });

  it("shows the suggestion cards with their languages and counts, and a click sends the card", () => {
    const l = load();
    l.tab(state());
    const cards = byClass(l.panel, "ov-card");
    assert.deepEqual(cards.map((c) => c.getAttribute("data-card")), ["finish", "repairs", "cleanup"]);
    const repairs = cards[1];
    assert.deepEqual(byClass(repairs, "ov-card-lang").map((li) => li.textContent), ["German: 7", "French: 1", "Japanese: 1"]);
    const button = repairs.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Repair 9 Texts")[0];
    button.click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "card", args: { id: "repairs" } });
  });

  it("puts the confirm bar next to what asked, and a running card says so", () => {
    const l = load();
    l.tab({ ...state({}, { confirmFor: "card:finish", busy: "card:repairs" }), confirm: { id: "c9", text: "Translate 48 missing texts?", action: "Translate 48 Texts" } });
    const finish = byClass(l.panel, "ov-card").find((c) => c.getAttribute("data-card") === "finish")!;
    const bar = one(finish, "kit-confirm");
    assert.ok(bar.textContent.includes("Translate 48 missing texts?"));
    const repairs = byClass(l.panel, "ov-card").find((c) => c.getAttribute("data-card") === "repairs")!;
    assert.ok(visible(one(repairs, "ov-card-running")));
    bar.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Translate 48 Texts")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: "overview", confirmId: "c9" });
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
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: "overview", op: "dismiss", args: { target: "lang:de" } });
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "addResource", args: { file: files[0], target: "notes" } });
    // Once the file's note is gone, the outcome still shows under the notes.
    l.tab(state({}, {}, { notesResult: { level: "ok", line: "package.nls.json was added." } }));
    assert.ok(one(one(l.panel, "ov-notes"), "ov-result").textContent.includes("package.nls.json was added."));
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "addAllResources", args: null });
    // The question opens in the same card (inline, no dialog) and its button confirms.
    l.tab({ ...two, confirmFor: "notes", confirm: { id: "c5", text: "Add 2 extension text files to the settings?", action: "Add All 2 to Settings" } });
    const bar = one(one(l.panel, "ov-note-group"), "kit-confirm");
    assert.ok(bar.textContent.includes("Add 2 extension text files"));
    bar.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Add All 2 to Settings")[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "confirm", tab: "overview", confirmId: "c5" });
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "previewManifestText", args: null });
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "writeManifestText", args: null });
    buttonsNamed(card, "Cancel")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "cancelManifestText", args: null });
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
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "previewManifestText", args: null });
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
    assert.ok(bar.textContent.includes("1 change to the project's languages is not saved yet."));
    bar.findAll((el) => el.tagName === "button")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "save", args: null });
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
    // The part's header (the pill's place) carries its own next step.
    assert.ok(byClass(notes, "kit-fold-note").some((n) => n.textContent.length > 0));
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

  it("shows the prerequisite, no-files, only-English and failed cards", () => {
    const l = load();
    l.tab(state({ prereq: passed("prereq", { ...PRE, state: "no_python" as const }) }));
    assert.ok(l.panel.textContent.includes("Python is needed"));
    const link = l.panel.findAll((el) => el.tagName === "a")[0];
    assert.equal(link.getAttribute("href"), "https://www.python.org/downloads/");
    l.tab(state({ project: passed("project", fixture<ProjectCheck>("project-check.no-files.json")) }));
    assert.ok(l.panel.textContent.includes("No translation files found"));
    l.panel.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Choose Translation File")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "overview", op: "pickSource", args: null });
    l.tab(state({ project: passed("project", fixture<ProjectCheck>("project-check.only-english.json")) }));
    assert.ok(l.panel.textContent.includes("1,380 texts in English, no other language yet."));
    assert.equal(l.panel.findAll((el) => el.classList.contains("btn-primary") && visible(el)).length, 1);
    const good = passed("project", fixture<ProjectCheck>("project-check.ok.json"));
    l.tab(state({ project: { kind: "project", at: "x", ok: false, data: null, lastGood: { at: good.at, data: good.data },
      error: { line: "A translation file cannot be read.", log: "R\\x.log" } } }));
    assert.equal(one(l.panel, "kit-failure").getAttribute("role"), "alert");
    assert.ok(l.panel.textContent.includes("Last good check: 2 min ago"));
    assert.equal(byClass(l.panel, "ov-row").length, 8, "the last good result stays below");
  });

  it("shows the settings notes with the no-files, only-English and first-failure cards, colored by the worst", () => {
    const l = load();
    const red = { rule_id: "settings.check_failed", severity: "high", detail: "A settings check stopped.", evidence: "x.rule" };
    const low = { rule_id: "resx.default_empty_value", severity: "low", detail: "Empty default values.", evidence: "Site/Pages.resx" };
    // No translation files (a .resx project): the notes sit under the card, open, yellow, with the next step.
    l.tab(state({ project: passed("project", { ...fixture<ProjectCheck>("project-check.no-files.json"), settings_notes: [low] }) }));
    let notes = one(l.panel, "ov-notes");
    assert.ok(notes.classList.contains("level-attention"));
    assert.ok(notes.textContent.includes("Empty default values."));
    assert.ok(notes.textContent.includes("Each card says what to change and where"));
    // Only English with a red note: the part is red.
    l.tab(state({ project: passed("project", { ...fixture<ProjectCheck>("project-check.only-english.json"), settings_notes: [low, red] }) }));
    notes = one(l.panel, "ov-notes");
    assert.ok(notes.classList.contains("level-problem"));
    // A first failure (no good result before it): the failure card and the failed run's notes together.
    l.tab(state({ project: { kind: "project", at: "x", ok: false, data: null, lastGood: null,
      error: { line: "A translation file cannot be read." },
      partial: { ...fixture<ProjectCheck>("project-check.failed.json"), settings_notes: [low] } } }));
    assert.equal(one(l.panel, "kit-failure").getAttribute("role"), "alert");
    assert.ok(one(l.panel, "ov-notes").textContent.includes("Empty default values."));
    // No notes at all: green, and it says so.
    l.tab(state({ project: passed("project", fixture<ProjectCheck>("project-check.no-files.json")) }));
    notes = one(l.panel, "ov-notes");
    assert.ok(notes.classList.contains("level-ok"));
    assert.ok(notes.textContent.includes("No notes on the project's settings."));
  });

  it("offers Check Every Project only to developers", () => {
    const user = load();
    user.tab(state());
    assert.ok(!user.panel.textContent.includes("Check Every Project"));
    const dev = load(true);
    dev.tab(state({}, {}, { dev: true }));
    dev.panel.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Check Every Project")[0].click();
    assert.deepEqual(ops(dev.posted).at(-1), { type: "op", tab: "overview", op: "checkAll", args: null });
    // The result and its fix are drawn in the Developer section, beside the button.
    dev.tab(state({}, {}, { dev: true, devResult: { level: "attention", line: "Nothing was checked.",
      action: { label: "Open Projects", tab: "projects" } } }));
    const section = one(dev.panel, "ov-dev");
    assert.ok(section.textContent.includes("Nothing was checked."));
    assert.ok(section.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Open Projects").length === 1);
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
  return { box, add: button("Add Entries"), importer: button("Import from file"), file: row.findAll((el) => el.tagName === "input")[0] };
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
  const ctx = { op: (op: string, args: unknown) => { l.posted.push(JSON.parse(JSON.stringify({ type: "op", tab: "overview", op, args: args ?? null }))); },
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

  it("shows a hand-edited language name as a custom value with Replace with ticks, ticks read-only", () => {
    const l = load();
    const custom = settingsView({ varieties: { id: "D9", label: "D9", about: "a", outcome: null,
      items: [{ locale: "fr", name: "French", chosen: [], choices: ["French (France)", "French (Canada)"], custom: "Swiss French" }] } });
    choices(l, state({}, {}, { projectSettings: custom }));
    assert.ok(l.panel.textContent.includes("Custom value: Swiss French"));
    const ticks = l.panel.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "checkbox");
    assert.ok(ticks.length >= 2 && ticks.every((c) => c.disabled), "ticks are read-only while a custom name stands");
    const fix = l.panel.findAll((el) => el.tagName === "button" && el.textContent.trim() === "Replace with ticks")[0];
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
});
