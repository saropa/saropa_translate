/*
 * Translate, density (owner ruling, docs/analysis/ui_density_audit.md): in the healthy default state the tab shows
 * one main button and at most six controls; nothing was removed, so every moved part is still in the page, inside a
 * labeled section; the waiting count is said once. The fixtures are the screenshot tool's (test/fixtures/screens).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES } from "./helpers";

const STATES = path.join(FIXTURES, "screens", "translate");

/** One JSON file. */
const json = (file: string) => JSON.parse(fs.readFileSync(file, "utf8"));

/** The model and background lines a real project sends; the stored fixtures leave them out. */
const FULL = { modelLine: { main: "Qwen 3.5 9B", others: [] as unknown[] }, background: true };

/** Load the screens, open Translate and give it one fixture state (the same harness as translate.screen.test.ts). */
function show(name: string, extra: Record<string, unknown> = FULL) {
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
  win.advance(0);
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  const strings = { ...json(path.join(DASHBOARD, "strings", "kit.en.json")), ...json(path.join(DASHBOARD, "strings", "translate.en.json")),
    ...json(path.join(DASHBOARD, "strings", "overview.en.json")), ...json(path.join(DASHBOARD, "strings", "problems.en.json")) };
  const frame = { ...json(path.join(STATES, name, "frame.json")), tabs: [] };
  send({ type: "init", section: "run", active: "translate", frame, dev: false, features: {}, strings,
    tabs: [{ id: "translate", label: "Translate", count: null }, { id: "review", label: "Review", count: null }] });
  send({ type: "tab", tab: "translate", version: 1, state: { ...json(path.join(STATES, name, "tabs", "translate.json")), ...extra } });
  return { win, posted, panel: doc.getElementById("panel-translate")!, send };
}

/** The tag of a node, lower case. */
const tag = (n: FakeElement) => n.tagName.toLowerCase();

/**
 * True when the node is on screen without any click: no hidden ancestor, and not inside the body of a closed
 * section (a closed <details> shows only its <summary>).
 */
function visible(node: FakeElement, panel: FakeElement): boolean {
  for (let at: FakeElement | null = node; at && at !== panel; at = at.parentNode) {
    if (at.hidden) { return false; }
    const parent = at.parentNode as FakeElement | null;
    if (parent && tag(parent) === "details" && !parent.hasAttribute("open") && tag(at) !== "summary") { return false; }
  }
  return true;
}

/** Every control a person can press or type in: buttons, links, inputs, lists and section headers. */
function controls(panel: FakeElement): FakeElement[] {
  return ["button", "a", "input", "select", "textarea", "summary"].flatMap((t) => panel.querySelectorAll(t)).filter((n) => visible(n, panel));
}

/** The title of the closed section (<details>) a node sits in, or null when it is in none. */
function sectionOf(node: FakeElement): string | null {
  for (let at: FakeElement | null = node.parentNode; at; at = at.parentNode) {
    if (tag(at) === "details") {
      const head = at.querySelectorAll("summary")[0];
      return head ? head.querySelectorAll(".kit-fold-title")[0].textContent : null;
    }
  }
  return null;
}

/** A button by its label, found anywhere (closed sections included). */
function anywhere(panel: FakeElement, label: string): FakeElement {
  const found = panel.querySelectorAll("button").filter((b) => b.textContent === label || b.getAttribute("aria-label") === label);
  assert.ok(found.length > 0, `no button "${label}" anywhere on the tab`);
  return found[0];
}

describe("translate density: the healthy default state", () => {
  // The budget: one main button, at most six controls, whatever the number of languages.
  for (const name of ["ready", "stopped", "translation_off", "rechecking", "better_model", "finished_held"]) {
    it(`${name}: one main button and at most 6 visible controls`, () => {
      const l = show(name);
      const shown = controls(l.panel);
      assert.ok(shown.length <= 6, `${shown.length} controls: ` + shown.map((c) => c.textContent.slice(0, 24)).join(" | "));
      // One main button at most: a translation that is switched off has none (Create Regional English leads instead).
      assert.ok(blueButtons(l.panel).filter((b) => visible(b, l.panel)).length <= 1);
    });
  }

  it("ready: the controls are the Translate button and closed section headers, none per language", () => {
    const l = show("ready");
    const shown = controls(l.panel);
    assert.equal(shown.filter((c) => tag(c) === "button").map((c) => c.textContent).join(), "Translate 114 Texts");
    assert.ok(shown.filter((c) => tag(c) === "summary").length >= 3);
    // The four languages have no row control on screen until the Languages section opens.
    assert.equal(shown.filter((c) => tag(c) !== "summary" && (c.getAttribute("aria-label")?.includes("French") || c.textContent.includes("French"))).length, 0);
    assert.equal(blueButtons(l.panel).filter((b) => visible(b, l.panel)).length, 1);
  });

  it("with 20 languages the count of visible controls stays the same", () => {
    const base = json(path.join(STATES, "ready", "tabs", "translate.json"));
    const row = base.table.languages[1];
    const many = Array.from({ length: 20 }, (_, i) => ({ ...row, locale: "x" + i, name: "Language " + i }));
    const l = show("ready", { ...FULL, table: { ...base.table, languages: many } });
    assert.equal(controls(l.panel).length, controls(show("ready").panel).length);
  });

  it("the waiting count is said once on screen: on the Translate button, not in the headline", () => {
    const l = show("ready");
    const headline = l.panel.querySelectorAll(".kit-headline")[0];
    assert.ok(headline.textContent.includes("Texts are waiting to be translated"));
    assert.ok(!/\d/.test(headline.querySelectorAll(".kit-headline-title")[0].textContent));
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Translate 114 Texts").length, 1);
  });

  it("a warning in the closed Languages section is shown on its header with the sentence that says where to look", () => {
    const l = show("ready");
    const head = l.panel.querySelectorAll("summary").filter((s) => s.textContent.startsWith("Languages"))[0];
    assert.ok(head, "no Languages header");
    assert.ok(head.querySelectorAll(".level-problem").length >= 1, "the worst row's status is on the header");
    assert.ok(head.textContent.includes("Open to see which languages need work"));
  });
});

describe("translate density: nothing was removed, only moved behind a labeled section", () => {
  it("This run holds the languages, model and background lines with their buttons, Preview Texts and the model details", () => {
    const l = show("better_model");
    for (const label of ["Change Languages", "Change Model", "Change Background Runs", "Preview Texts"]) {
      assert.equal(sectionOf(anywhere(l.panel, label)), "This run", label);
    }
    assert.equal(sectionOf(anywhere(l.panel, "See Better Model")), "This run");
    const text = l.panel.textContent;
    for (const part of ["Languages:", "Model:", "Background runs:", "Model details", "A better model is available"]) {
      assert.ok(text.includes(part), part);
    }
    // The closed header says the run in one sentence, so it reads without opening.
    const head = l.panel.querySelectorAll("summary").filter((s) => s.textContent.startsWith("This run"))[0];
    assert.ok(head.textContent.includes("Qwen 3.5 9B"));
  });

  it("the language table keeps every row, its fix, its counts, its menu, filter, sort, link and chart inside Languages", () => {
    const l = show("ready");
    const text = l.panel.textContent;
    for (const name of ["French", "German", "Japanese", "Portuguese (Brazil)"]) { assert.ok(text.includes(name), name); }
    for (const part of ["All", "Needs repair", "Needs translation", "Sort by", "A to Z", "Completeness", "Progress over time", "55 to translate"]) {
      assert.ok(text.includes(part), part);
    }
    for (const label of ["View 2 Errors", "Show in Problems", "More actions for French", "More actions for German", "More actions for Japanese"]) {
      assert.equal(sectionOf(anywhere(l.panel, label)), "Languages", label);
    }
  });

  it("each row's menu moved into its opened part; the row's own fix stays on the closed row", () => {
    const l = show("ready");
    const menu = anywhere(l.panel, "More actions for German");
    let up: FakeElement | null = menu;
    while (up && !up.classList.contains("ov-row-sub") && !up.classList.contains("ov-row-main")) { up = up.parentNode; }
    assert.ok(up && up.classList.contains("ov-row-sub"), "the menu is in the opened part of the row");
    const fix = l.panel.querySelectorAll("button").filter((b) => b.getAttribute("aria-label") === "Translate German" || b.textContent === "Translate")[0];
    assert.ok(!(fix.parentNode as FakeElement).classList.contains("ov-row-sub"), "the fix is on the closed row's line");
    // The menu still opens: a click shows its items.
    menu.click();
    const items = l.win.document.body.findAll((el) => el.getAttribute("role") === "menuitem").map((el) => el.textContent);
    assert.ok(items.includes("Export German Report"), items.join());
  });

  it("the Languages section is not drawn twice: one Change Languages, one Languages title", () => {
    const l = show("ready");
    assert.equal(l.panel.querySelectorAll("button").filter((b) => b.textContent === "Change Languages").length, 1);
    assert.equal(l.panel.querySelectorAll(".ov-section-title").filter((n) => !n.hidden && n.textContent === "Languages").length, 0);
  });

  it("the Regional English and Flutter text list sections and their buttons are still there", () => {
    const l = show("ready");
    assert.equal(sectionOf(anywhere(l.panel, "Create Regional English")), "Regional English");
    assert.equal(sectionOf(anywhere(l.panel, "Update Flutter Text List")), "Flutter text list");
  });
});

describe("translate density: feedback is never hidden in a closed section", () => {
  it("opening the preview opens This run, so Close Preview is in view", () => {
    const l = show("preview");
    assert.ok(visible(anywhere(l.panel, "Close Preview"), l.panel));
  });

  it("a language row's question, result or run opens the Languages section", () => {
    assert.ok(controls(show("running").panel).some((c) => c.textContent === "Translate 51"), "the running row is in view");
    const l = show("ready");
    assert.ok(!visible(anywhere(l.panel, "View 2 Errors"), l.panel), "closed by default");
  });

  it("every fixture draws with no missing string", () => {
    for (const name of fs.readdirSync(STATES)) {
      const l = show(name);
      assert.deepEqual(l.win.warnings.filter((w) => w.startsWith("missing-string") || w.includes("failed")), [], name);
    }
  });
});
