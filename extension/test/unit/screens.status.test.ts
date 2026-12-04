/*
 * The shared status, flag and context menu components of the UI kit (style guide 5.4), in the fake DOM.
 * Isolation: only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { STATUS_ICONS } from "../../src/screens/status";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Kit = Record<string, any>;

/** The kit with its English strings, in a fresh fake window. */
function load(): { win: FakeWindow; kit: Kit } {
  const win = new FakeWindow();
  win.useFakeTimers();
  runScripts(win, ["js/i18n.js", "js/screens/flags.js", "js/screens/kit.js"].map((f) => path.join(DASHBOARD, f)));
  (win.SaropaI18n as { setStrings(s: object): void })
    .setStrings(JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8")));
  return { win, kit: win.SaropaKit as Kit };
}

const has = (el: FakeElement, cls: string): boolean => el.findAll((n) => n.classList.contains(cls)).length > 0;

describe("status component", () => {
  it("each level has its color class, icon and word, matching the extension's map", () => {
    const { kit } = load();
    for (const [level, { icon }] of Object.entries(STATUS_ICONS)) {
      const badge = kit.status({ level }).node as FakeElement;
      assert.ok(badge.classList.contains("level-" + level), level);
      assert.ok(badge.textContent.length > 1, level + " has a word");
      assert.ok(has(badge, "codicon-" + icon.split("~")[0]), level + " has its icon");
      const card = kit.statusFrame(kit.el("div"), level) as FakeElement;
      assert.ok(card.classList.contains("kit-framed") && card.classList.contains("level-" + level));
    }
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "screens.css"), "utf8");
    // The level's color is on its icon only; a framed box draws no colored edge (style guide 5.4, owner:
    // "heavy left color bars").
    assert.ok(/\.kit-status \.codicon\s*\{\s*color:\s*var\(--status-color\)/.test(css));
    assert.ok(!/border-left:\s*3px solid var\(--status-color\)/.test(css));
  });

  it("kit tones map to levels; none means no status", () => {
    const { kit } = load();
    assert.deepEqual(["ok", "warn", "bad", "missing", "info", undefined].map((t) => kit.level(t)),
      ["ok", "attention", "problem", "attention", null, null]);
    assert.equal(kit.status({}).node.hidden, true);
  });

  it("headline, failure, unavailable, ring and rows carry a status", () => {
    const { kit } = load();
    assert.ok(kit.headline({ tone: "bad", title: "t" }).classList.contains("level-problem"));
    assert.ok(has(kit.failure({ line: "l" }), "level-problem"));
    assert.ok(kit.unavailable({ title: "t", why: "w" }).classList.contains("level-attention"));
    assert.ok(kit.ring({ clean: 1, warnings: 0, broken: 1, missing: 0 }).node.classList.contains("level-problem"));
    assert.ok(kit.ring({ clean: 2, warnings: 0, broken: 0, missing: 0 }).node.classList.contains("level-ok"));
    const list = kit.groupedList({ groups: [{ id: "g", title: "G", tone: "warn", rows: [{ id: "r", label: "R", level: "ok" }] }] });
    const rows = (list.node as FakeElement).findAll((n) => n.classList.contains("kit-row"));
    assert.ok(rows[0].classList.contains("level-ok"));
  });
});

describe("language flags", () => {
  it("every language's country has its file, and only those are shipped", () => {
    const { win } = load();
    const flags = win.SaropaFlags as { SHIPPED: string[] };
    const files = fs.readdirSync(path.join(DASHBOARD, "flags")).filter((f) => f.endsWith(".svg")).map((f) => f.slice(0, -4));
    assert.deepEqual(files.sort(), [...flags.SHIPPED].sort());
  });

  it("a shown variety name decides the flag over the bare code", () => {
    const { win, kit } = load();
    const country = (win.SaropaFlags as { country(l: string, o?: object, n?: string): string | null }).country;
    // The reported bug: pt named Brazilian drew Portugal.
    assert.equal(country("pt", {}, "Brazilian Portuguese"), "br");
    assert.equal(country("pt", {}, "European Portuguese"), "pt");
    assert.equal(country("pt", {}, "Portuguese"), "pt");
    assert.equal(country("zh", {}, "Traditional Chinese"), "tw");
    // The user's own flag choice still wins; a name of another language is ignored.
    assert.equal(country("pt", { pt: "pt" }, "Brazilian Portuguese"), "pt");
    assert.equal(country("de", {}, "Brazilian Portuguese"), "de");
    // Two varieties in one name: no single flag agrees with it.
    assert.equal(country("pt", {}, "European Portuguese and Brazilian Portuguese"), null);
    assert.equal(kit.flag("pt", { name: "Brazilian Portuguese" }).getAttribute("src"), "flags/br.svg");
  });

  it("override, exact tag, region, language; unknown gets the neutral badge", () => {
    const { win, kit } = load();
    const country = (win.SaropaFlags as { country(l: string, o?: object): string | null }).country;
    assert.equal(country("pt_BR"), "br");
    assert.equal(country("en"), "us");
    assert.equal(country("es-US"), "us");
    assert.equal(country("de-AT"), "de");
    assert.equal(country("en", { en: "gb" }), "gb");
    assert.equal(country("en", { en: "zz" }), "us");
    assert.equal(country("xx"), null);
    assert.equal(kit.flag("de").getAttribute("src"), "flags/de.svg");
    assert.equal(kit.flag("xx").textContent, "XX");
    kit.setFlags({ de: "ch", en: "gb" });
    assert.equal(kit.flag("en").getAttribute("src"), "flags/gb.svg");
  });
});

describe("context menu", () => {
  const items = [{ id: "a", label: "A" }, { id: "b", label: "B", hidden: true }, { id: "c", label: "C" }];
  const entries = (win: FakeWindow): FakeElement[] => win.document.body.findAll((n) => n.getAttribute("role") === "menuitem");

  it("opens from the button, right-click and the menu keys; only items that apply", () => {
    const { win, kit } = load();
    const chosen: string[] = [];
    const menu = kit.menu({ label: "More actions for German", items, onSelect: (id: string) => chosen.push(id) });
    const row = kit.el("li") as FakeElement;
    menu.attach(row);
    menu.button.click();
    assert.deepEqual(entries(win).map((e) => e.textContent), ["A", "C"]);
    assert.equal(menu.button.getAttribute("aria-expanded"), "true");
    entries(win)[1].click();
    assert.deepEqual(chosen, ["c"]);
    assert.equal(entries(win).length, 0);
    assert.ok(row.fire("contextmenu").defaultPrevented);
    assert.equal(entries(win).length, 2);
    menu.close();
    row.fire("keydown", { key: "F10", shiftKey: true } as object);
    assert.equal(entries(win).length, 2);
  });

  it("arrows move, Escape closes and returns focus, and no items hides the button", () => {
    const { win, kit } = load();
    const menu = kit.menu({ label: "More", items });
    menu.button.focus();
    menu.button.click();
    const [first, last] = entries(win);
    assert.equal(win.document.activeElement, first);
    first.fire("keydown", { key: "ArrowDown" });
    assert.equal(win.document.activeElement, last);
    last.fire("keydown", { key: "ArrowDown" });
    assert.equal(win.document.activeElement, first);
    first.fire("keydown", { key: "Escape" });
    assert.equal(entries(win).length, 0);
    assert.equal(win.document.activeElement, menu.button);
    menu.update([]);
    assert.equal(menu.button.hidden, true);
  });
});

describe("save note and look rules (one container, borderless note, one signal)", () => {
  it("a saved note is borderless text with one check icon: no badge, no frame, no status word", () => {
    const { kit } = load();
    const note = kit.saveNote({ phase: "saved", level: "ok", line: "Saved.", logRef: null }, { saving: "Saving" }) as FakeElement;
    assert.ok(note.classList.contains("kit-note") && note.classList.contains("kit-note-ok"));
    assert.ok(!note.classList.contains("kit-framed"), "no frame");
    assert.equal(note.findAll((n) => n.classList.contains("kit-status")).length, 0, "no badge");
    assert.equal(note.findAll((n) => n.classList.contains("codicon")).length, 1, "one icon");
    assert.ok(note.textContent.includes("Saved."));
  });

  it("a green note removes itself after the fade; a refusal stays and offers Open Log", () => {
    const { win, kit } = load();
    const host = kit.el("div");
    const ok = kit.saveNote({ phase: "saved", level: "ok", line: "Saved.", logRef: null }, {}) as FakeElement;
    host.appendChild(ok);
    const opened: string[] = [];
    const bad = kit.saveNote({ phase: "refused", level: "problem", line: "Not saved.", logRef: "L.log" },
      { openLog: "Open Log", onOpenLog: (ref: string) => opened.push(ref) }) as FakeElement;
    host.appendChild(bad);
    assert.equal(bad.getAttribute("role"), "alert");
    assert.ok(!bad.classList.contains("kit-framed"));
    win.advance(5000);
    assert.equal(host.findAll((n: FakeElement) => n.classList.contains("kit-note-ok")).length, 0, "green note gone");
    assert.equal(host.findAll((n: FakeElement) => n.classList.contains("kit-note-bad")).length, 1, "refusal stays");
  });

  it("no switch draws an On or Off word beside its label, and the shared sheet holds the rules", () => {
    for (const f of ["engines", "overview", "translate", "settings"]) {
      const js = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", f + ".js"), "utf8");
      assert.ok(!js.includes("set-switch-word"), f + " draws a state word");
      assert.ok(!/class: "set-result"[^]{0,80}kit\.status\(\{ level: o\.level/.test(js), f + " stacks a badge in the save note");
    }
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "screens.css"), "utf8");
    assert.ok(css.includes(".kit-note-ok") && css.includes(".kit-card .kit-card"));
  });
});
