/*
 * The header's Expand All button (dashboard/js/screens/frame.js over kit.closedSections), renamed from
 * "Open Warnings" (plan 7, item 4): shown only while the shown tab has a closed section, and one press
 * opens every closed section, nested ones and list groups included, as the user's own choice.
 *
 * Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { aboutTexts, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

interface Section { node: FakeElement; isOpen(): boolean; setOpen(open: boolean): void }

interface Kit {
  about(text: string): FakeElement;
  el(tag: string, attrs?: object | null, children?: unknown): FakeElement;
  fold(spec: Record<string, unknown>): Section;
  status(spec: object): { node: FakeElement };
  chips(spec: object): { node: FakeElement };
  groupedList(spec: object): { node: FakeElement; update(groups: object[]): void };
}

/** The kit's English strings, as the extension sends them with init. */
const STRINGS = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));

/** A whole screen with two tabs; `draw` fills the first, the second stays empty. */
function screen(draw: (kit: Kit) => FakeElement[]) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const holder = win.document.createElement("div");
  holder.setAttribute("id", "screen");
  win.document.body.appendChild(holder);
  const sent: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: Record<string, unknown>) => sent.push(m), getState: () => undefined,
    setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  const kit = win.SaropaKit as unknown as Kit;
  win.advance(0);
  let panel: FakeElement | null = null;
  const register = (win.SaropaScreen as { register(id: string, impl: object): void }).register;
  register("issues", { mount: (node: FakeElement) => { panel = node; }, update: () => { panel!.replaceChildren(...draw(kit)); } });
  register("problems", { mount: () => undefined, update: () => undefined });
  const send = (msg: object) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "issues", dev: false, features: {}, strings: STRINGS,
    tabs: [{ id: "issues", label: "Issues" }, { id: "problems", label: "Problems" }],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  const redraw = (version: number) => send({ type: "tab", tab: "issues", state: {}, version });
  const button = () => holder.findAll((el) => el.classList.contains("screen-open-warnings"))[0];
  return { win, holder, sent, send, redraw, button };
}

describe("header button: Expand All opens every closed section", () => {
  it("is hidden when no section is closed", () => {
    const s = screen((kit) => {
      // Every section is open, whatever its level, so there is nothing to expand.
      const fine = kit.fold({ id: "fine", title: "Fine", level: "ok", open: true });
      const open = kit.fold({ id: "open", title: "Open", level: "problem", open: true });
      return [fine.node, open.node];
    });
    s.redraw(1);
    assert.equal(s.button().hidden, true);
  });

  it("opens marked, quiet, nested sections and list groups, remembers them and moves focus", () => {
    let made: Section[] = [];
    let list: FakeElement | null = null;
    const s = screen((kit) => {
      const marked = kit.fold({ id: "marked", title: "Marked", level: "attention" });
      // The mark is inside, and the section sits in another closed one.
      const inner = kit.fold({ id: "inner", title: "Inner", children: kit.status({ level: "problem" }).node });
      const outer = kit.fold({ id: "outer", title: "Outer", children: inner.node });
      // A section with no warning opens too: the button is Expand All, not Open Warnings.
      const quiet = kit.fold({ id: "quiet", title: "Quiet" });
      const groups = kit.groupedList({ foldId: "list", groups: [] });
      groups.update([{ id: "de", title: "German", collapsed: true, rows: [{ id: "r", label: "save", level: "attention" }] },
        { id: "fr", title: "French", collapsed: true, rows: [{ id: "q", label: "open" }] }]);
      made = [marked, outer, inner, quiet];
      list = groups.node;
      return [marked.node, outer.node, quiet.node, groups.node];
    });
    s.redraw(1);
    const button = s.button();
    assert.equal(button.hidden, false);
    // A native button, so Tab reaches it and Enter or Space press it; its words come from the catalog.
    assert.equal(button.tagName, "button");
    assert.equal(button.getAttribute("type"), "button");
    // VS Code's Expand All toolbar icon beside Refresh (style guide 5.2), not a boxed text button: the
    // label is its accessible name and the hint its tooltip.
    assert.ok(button.classList.contains("tool-btn"), "the toolbar icon look");
    assert.ok(button.findAll((el) => el.classList.contains("codicon-expand-all")).length === 1, "the expand-all icon");
    assert.equal(button.getAttribute("aria-label"), STRINGS["kit.header.expand_all"]);
    assert.equal(button.getAttribute("aria-label"), "Expand All");
    assert.equal(button.getAttribute("title"), STRINGS["kit.header.expand_all_hint"]);
    button.click();
    assert.deepEqual(made.map((f) => f.isOpen()), [true, true, true, true]);
    const toggles = list!.findAll((el) => el.classList.contains("kit-group-toggle"));
    assert.deepEqual(toggles.map((t) => t.getAttribute("aria-expanded")), ["true", "true"]);
    assert.deepEqual(s.sent.filter((m) => m.type === "fold").map((m) => [m.id, m.open]),
      [["marked", true], ["outer", true], ["inner", true], ["quiet", true], ["list:de", true], ["list:fr", true]]);
    assert.equal(button.hidden, true);
    const first = made[0].node.findAll((el) => el.tagName === "summary")[0];
    assert.equal(s.win.document.activeElement, first);
    assert.ok(s.holder.textContent.includes("Opened 6 sections"));
  });

  it("follows the shown tab", () => {
    const s = screen((kit) => [kit.fold({ id: "a", title: "A" }).node]);
    s.redraw(1);
    assert.equal(s.button().hidden, false);
    s.send({ type: "activate", tab: "problems" });
    assert.equal(s.button().hidden, true);
    s.send({ type: "activate", tab: "issues" });
    assert.equal(s.button().hidden, false);
  });
});

describe("Save Diagnostics in every screen's menu", () => {
  it("is offered on an empty screen, not drawn in the header, and runs the command", () => {
    const s = screen(() => []);
    s.redraw(1);
    const menu = s.holder.findAll((el) => el.classList.contains("screen-menu"))[0];
    assert.equal(menu.hidden, false, "the menu is there with nothing else in it");
    const button = s.holder.findAll((el) => String(el.tagName).toLowerCase() === "button" && el.textContent.includes("Save Diagnostics"))[0];
    assert.ok(button.classList.contains("kit-overflow"));
    button.click();
    assert.deepEqual({ ...s.sent.at(-1) }, { type: "command", command: "saropaTranslate.saveDiagnostics" });
  });
});

describe("kit.about: an explanation behind an (i)", () => {
  const WORDS = "How [the list](here:prev) is counted.";

  it("moves to its section's header, or the heading before it, and never stands twice after a redraw", () => {
    const s = screen((kit) => [
      kit.fold({ id: "a", title: "First", count: 1, open: true, children: [kit.about(WORDS), kit.el("p", null, "Body")] }).node,
      kit.fold({ id: "b", title: "Boxed", count: 1, children: [kit.el("div", null, [kit.about("Boxed words"), kit.el("p", null, "Body")])] }).node,
      kit.el("div", null, [kit.el("h3", null, "Heading"), kit.about("Heading words")]),
      kit.el("p", null, [kit.el("span", null, "A number"), kit.about("In its line")]),
    ]);
    s.redraw(1);
    s.redraw(2);
    const homes = s.holder.findAll((el) => el.classList.contains("kit-about")).map((el) => String((el.parentNode as FakeElement).tagName).toLowerCase());
    assert.deepEqual(homes, ["summary", "summary", "h3", "p"]);
    // The words without link markup, which a tooltip cannot follow; the keyboard and a screen reader get the same.
    assert.ok(aboutTexts(s.holder).startsWith("How the list is counted."));
    const mark = s.holder.findAll((el) => el.classList.contains("kit-about"))[0];
    assert.deepEqual([mark.getAttribute("tabindex"), mark.getAttribute("aria-label")], ["0", "How the list is counted."]);
  });

  it("replaces the one an earlier draw left when only the section's body is drawn again", () => {
    let fold: { node: FakeElement; body: FakeElement } | null = null;
    let n = 0;
    const s = screen((kit) => {
      n += 1;
      fold ??= kit.fold({ id: "a", title: "First", count: 1, open: true }) as unknown as { node: FakeElement; body: FakeElement };
      fold.body.replaceChildren(kit.about(`Words ${n}`));
      return [fold.node];
    });
    s.redraw(1);
    s.redraw(2);
    assert.equal(aboutTexts(s.holder), "Words 2");
  });
});
