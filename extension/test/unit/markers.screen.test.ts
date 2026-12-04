/*
 * One marker per status (owner ruling: "stop showing multiple levels of warnings"). A warning or error
 * is marked once, by the outermost box that carries it; nothing inside repeats its border, badge, tint
 * or warning icon at the same or a lower severity. kit.settleMarkers enforces it and host.js runs it
 * after every tab redraw, so these tests guard both the rule and that every tab gets it.
 *
 * Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** The kit's API, loosely typed: the tests call into plain JavaScript. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Kit = Record<string, any>;

/** The kit's English catalog, so default badge words are real words. */
function kitStrings(): Record<string, string> {
  return JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));
}

/** The kit alone in a fake window. */
function loadKit(): { win: FakeWindow; kit: Kit } {
  const win = new FakeWindow();
  win.useFakeTimers();
  runScripts(win, ["i18n.js", "screens/kit.js"].map((f) => path.join(DASHBOARD, "js", f)));
  (win.SaropaI18n as { setStrings(s: Record<string, string>): void }).setStrings(kitStrings());
  return { win, kit: win.SaropaKit as Kit };
}

const SEVERITY: Record<string, number> = { "level-attention": 1, "level-problem": 2 };
const MARK_ICONS = ["codicon-warning", "codicon-error", "codicon-circle-slash", "codicon-circle-outline"];
const ICON_TONES: Record<string, number> = { "tone-warn": 1, "tone-missing": 1, "tone-bad": 2 };

/** The warning severity an element shows as a marker (0 when it is not one, or is quieted or hidden). */
function shownSeverity(el: FakeElement): number {
  if (el.classList.contains("kit-quiet") || el.hidden) {
    return 0;
  }
  const isFrame = el.classList.contains("kit-framed");
  const isBadge = el.classList.contains("kit-status");
  if (isFrame || isBadge) {
    return Object.keys(SEVERITY).reduce((n, c) => n || (el.classList.contains(c) ? SEVERITY[c] : 0), 0);
  }
  if (el.classList.contains("codicon") && MARK_ICONS.some((c) => el.classList.contains(c))) {
    return Object.keys(ICON_TONES).reduce((n, c) => n || (el.classList.contains(c) ? ICON_TONES[c] : 0), 0);
  }
  return 0;
}

/**
 * Every marker that repeats an outer box's warning: a box, badge or icon of the same or lower
 * severity under a shown warning box, other than that box's own first badge and first icon in its
 * own content. An empty list is the rule kept. Independent of the kit's walker on purpose, so a bug
 * in one is not hidden by the same bug in the other.
 */
function stackedMarkers(root: FakeElement): string[] {
  const found: string[] = [];
  const walk = (node: FakeElement, max: number, owner: { sev: number; badge: boolean; icon: boolean } | null) => {
    node.children.forEach((child) => {
      // A refused write's line is a failure of its own (kit.setRowError), not a repeat.
      if (!(child instanceof FakeElement) || child.tagName === "button" || child.hidden || child.classList.contains("kit-row-status")) {
        return;
      }
      const sev = shownSeverity(child);
      const isBadge = child.classList.contains("kit-status");
      const isIcon = child.classList.contains("codicon");
      if (sev && (isBadge || isIcon)) {
        const slot = isBadge ? "badge" : "icon";
        if (owner && !owner[slot] && owner.sev === sev) {
          owner[slot] = true;
        } else if (sev <= max) {
          found.push(slot + " " + child.className + " '" + child.textContent + "'");
        }
        return;
      }
      if (sev && child.classList.contains("kit-framed")) {
        if (sev <= max) {
          found.push("box " + child.className);
        }
        walk(child, Math.max(sev, max), sev > max ? { sev, badge: false, icon: false } : null);
        return;
      }
      // A quieted box owns nothing; its marks answer to the box around it.
      walk(child, max, child.classList.contains("kit-quiet") ? null : owner);
    });
  };
  walk(root, 0, null);
  return found;
}

/** The owner's first screenshot: a yellow card, a "Needs attention" row inside it, and its confirm bar. */
function screenshotOne(kit: Kit): { card: FakeElement; rowBadge: FakeElement; confirm: FakeElement; cardBadge: FakeElement } {
  const cardBadge = kit.status({ level: "attention", compact: true }).node;
  const rowBadge = kit.status({ level: "attention" }).node;
  const confirm = kit.confirmBar({ text: "Allow changes?", label: "Allow Changes" }, {});
  const card = kit.statusFrame(kit.el("div", { class: "kit-card" }, [
    kit.el("h2", { class: "kit-headline-title" }, [cardBadge, kit.el("span", { text: "Overview" })]),
    kit.el("div", { class: "kit-approval" }, [kit.el("p", { class: "kit-approval-text" }, [rowBadge,
      kit.el("span", { text: "Changes are not approved yet." })])]),
    confirm]), "attention");
  return { card, rowBadge, confirm, cardBadge };
}

describe("one marker per status (kit.settleMarkers)", () => {
  it("leaves only the outer card's badge in the owner's first screenshot", () => {
    const { kit } = loadKit();
    const s = screenshotOne(kit);
    const root = kit.el("div", null, s.card);
    assert.ok(stackedMarkers(root).length > 0, "the unsettled tree repeats the warning (the defect)");
    kit.settleMarkers(root);
    assert.deepEqual(stackedMarkers(root), []);
    assert.equal(s.cardBadge.classList.contains("kit-quiet"), false, "the card keeps its own badge");
    assert.equal(s.rowBadge.classList.contains("kit-quiet"), true, "the row's repeat badge is quieted");
    assert.equal(s.confirm.classList.contains("kit-quiet"), true, "the inline confirmation is neutral");
    const warnIcon = s.confirm.findAll((el) => el.classList.contains("codicon-warning"))[0];
    assert.equal(warnIcon.classList.contains("kit-quiet"), true, "no warning icon inside the yellow card");
  });

  it("keeps one marker for a group of yellow rows in a yellow section (second screenshot)", () => {
    const { kit } = loadKit();
    const rows = ["Folder A is missing", "Folder B is missing", "Folder C is missing"].map((text) =>
      kit.statusFrame(kit.el("li", { class: "set-item" }, [kit.el("div", { class: "set-item-head" }, [
        kit.el("span", { text }), kit.status({ level: "attention" }).node])]), "attention"));
    const section = kit.fold({ id: "settings.setup", title: "Setup check", level: "attention",
      children: kit.el("ul", null, rows) });
    const root = kit.el("div", null, section.node);
    kit.settleMarkers(root);
    assert.deepEqual(stackedMarkers(root), []);
    assert.ok(rows.every((r: FakeElement) => r.classList.contains("kit-quiet")), "every row is drawn plain");
    const shownBadges = root.findAll((el: FakeElement) => el.classList.contains("kit-status") && shownSeverity(el) > 0);
    assert.equal(shownBadges.length, 1, "one badge for the group, on the section header");
  });

  it("lets a higher severity inside mark itself, and leaves green and controls alone", () => {
    const { kit } = loadKit();
    const red = kit.statusFrame(kit.el("li", null, kit.status({ level: "problem" }).node), "problem");
    const green = kit.statusFrame(kit.el("li", null, kit.status({ level: "ok" }).node), "ok");
    const chip = kit.statusFrame(kit.el("button", { class: "kit-chip" }, kit.icon("warning", { tone: "warn" })), "warn");
    const box = kit.statusFrame(kit.el("section", null, [kit.status({ level: "attention" }).node, red, green, chip]), "attention");
    const root = kit.el("div", null, box);
    kit.settleMarkers(root);
    assert.deepEqual(stackedMarkers(root), []);
    assert.equal(red.classList.contains("kit-quiet"), false, "an error inside a warning still shows");
    assert.equal(green.classList.contains("kit-quiet"), false, "green is not a warning");
    assert.equal(chip.classList.contains("kit-quiet"), false, "a filter chip is a control, not a marker");
  });

  it("keeps a badge's own word as plain text and hides a badge that only repeats the level", () => {
    const { kit } = loadKit();
    const custom = kit.status({ level: "attention", word: "Not installed" }).node;
    const plain = kit.status({ level: "attention" }).node;
    const box = kit.statusFrame(kit.el("div", null, [kit.status({ level: "attention" }).node,
      kit.el("p", null, [custom, plain])]), "attention");
    kit.settleMarkers(kit.el("div", null, box));
    assert.ok(custom.classList.contains("kit-quiet") && custom.classList.contains("is-custom"));
    assert.ok(plain.classList.contains("kit-quiet") && !plain.classList.contains("is-custom"));
    // The CSS draws the two differently: the word stays, the repeat is gone.
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "screens.css"), "utf8");
    const repeat = /\.kit-status\.kit-quiet:not\(\.is-custom\):not\(\.is-lower\)\s*\{([^}]*)\}/.exec(css);
    assert.ok(repeat, "the repeat badge has its own rule");
    // Out of sight, not out of the page: display:none would take the word from a screen reader.
    assert.match(repeat[1], /clip-path:\s*inset\(50%\)/);
    assert.doesNotMatch(repeat[1], /display:\s*none|visibility:\s*hidden/);
    // Absolute boxes escape a scrolling list and made the page scroll far past its end.
    assert.doesNotMatch(repeat[1].replace(/\/\*[\s\S]*?\*\//g, ""), /position:\s*(absolute|fixed)/);
    assert.equal(plain.textContent, "Needs attention", "the quieted badge still holds its word");
    // A status box draws no edge at all (owner: "heavy left color bars"), so there is no edge to quiet; its
    // first status icon is its one mark.
    assert.doesNotMatch(css.replace(/\/\*[\s\S]*?\*\//g, ""), /\.kit-framed[^{}]*\{[^}]*border/);
    assert.match(css, /\.kit-confirm\.kit-quiet\s*\{\s*background:\s*transparent/);
  });

  it("gives the marks back when the outer box stops being a warning, and is stable on a second pass", () => {
    const { kit } = loadKit();
    const s = screenshotOne(kit);
    const root = kit.el("div", null, s.card);
    kit.settleMarkers(root);
    const before = root.findAll(() => true).map((el: FakeElement) => el.className).join("|");
    kit.settleMarkers(root);
    assert.equal(root.findAll(() => true).map((el: FakeElement) => el.className).join("|"), before, "a second pass changes nothing");
    kit.statusFrame(s.card, null);
    kit.settleMarkers(root);
    assert.equal(s.rowBadge.classList.contains("kit-quiet"), false);
    assert.equal(s.confirm.classList.contains("kit-quiet"), false, "a confirmation on its own keeps its warning look");
  });
});

describe("one marker per status: hidden parts and group levels", () => {
  it("does not let a badge under a hidden holder take the box's one badge slot", () => {
    const { kit } = loadKit();
    const unseen = kit.status({ level: "attention" }).node;
    const visible = kit.status({ level: "attention" }).node;
    const holder = kit.el("div", { hidden: true }, unseen);
    const box = kit.statusFrame(kit.el("div", null, [holder, visible]), "attention");
    const root = kit.el("div", null, box);
    kit.settleMarkers(root);
    assert.equal(visible.classList.contains("kit-quiet"), false, "the one badge on screen stays");
    // Shown again, the pass host.js runs on the "hidden" change settles the newcomer.
    holder.hidden = false;
    kit.settleMarkers(root);
    assert.deepEqual(stackedMarkers(root), []);
  });

  it("keeps the step chart's frame color off the waiting badges, and gives a framed section no box", () => {
    const css = (name: string) => fs.readFileSync(path.join(DASHBOARD, "css", name), "utf8");
    assert.match(css("tabs/engines.css"), /\.engines-waiting\s*\{[^}]*--status-color:\s*initial/);
    // A section with a status is a flat fold: no padding or edge of its own around the framed section.
    assert.doesNotMatch(css("screens.css"), /\.kit-fold\.kit-framed\s*\{/);
  });

  it("takes a group's level from its worst warning row, and none from green or checking rows", () => {
    const { kit } = loadKit();
    assert.equal(kit.worstWarning(["ok", "attention", "problem"]), "problem");
    assert.equal(kit.worstWarning(["ok", "attention", "checking"]), "attention");
    assert.equal(kit.worstWarning(["ok", "checking"]), null);
    assert.equal(kit.worstWarning([]), null);
  });
});

describe("one marker per status: headline, lower levels and refused writes", () => {
  /** True when el is drawn as a mark (not quieted). */
  const loud = (el: FakeElement) => !el.classList.contains("kit-quiet");
  const find = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));

  it("marks a headline, failure and unavailable box with its border and one badge, no large icon", () => {
    const { kit } = loadKit();
    const boxes = [kit.headline({ tone: "warn", title: "Needs work" }), kit.headline({ tone: "bad", title: "Broken" }),
      kit.headline({ tone: "missing", title: "Missing" }), kit.failure({ line: "The check did not finish." }),
      kit.unavailable({ title: "No Python", why: "Install it." })];
    boxes.forEach((box: FakeElement) => {
      const root = kit.el("div", null, box);
      kit.settleMarkers(root);
      const large = find(root, "codicon").filter((i) => i.parentNode!.classList.contains("kit-headline-title") && loud(i));
      assert.equal(large.length, 0, "large icon beside the badge: " + box.textContent);
      assert.equal(find(root, "kit-status").filter(loud).length, 1, box.textContent);
    });
  });

  it("keeps the large icon of a box that has no badge (a confirmation on its own)", () => {
    const { kit } = loadKit();
    const root = kit.el("div", null, kit.confirmBar({ text: "Sure?", label: "Yes" }, {}));
    kit.settleMarkers(root);
    assert.equal(find(root, "codicon-warning").filter(loud).length, 1);
  });

  it("tells a yellow row from a red row inside a red box, without a second colored box", () => {
    const { kit } = loadKit();
    const row = (level: string) => kit.statusFrame(kit.el("li", null, kit.status({ level, compact: true }).node), level);
    const yellow = row("attention");
    const red = row("problem");
    const box = kit.statusFrame(kit.el("section", null, [kit.status({ level: "problem" }).node, yellow, red]), "problem");
    const root = kit.el("div", null, box);
    kit.settleMarkers(root);
    assert.ok(!loud(yellow) && !loud(red), "neither row has a colored box");
    const [yellowBadge, redBadge] = [find(yellow, "kit-status")[0], find(red, "kit-status")[0]];
    assert.ok(!loud(yellowBadge) && yellowBadge.classList.contains("is-lower"), "the lower level keeps a muted word");
    assert.ok(!loud(redBadge) && !redBadge.classList.contains("is-lower"), "the same level is only implied by the box");
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "screens.css"), "utf8");
    assert.match(css, /\.kit-status\.kit-quiet\.is-lower \.sr-only\s*\{[^}]*position:\s*static/);
    // The box turning yellow makes the yellow row an equal again.
    kit.statusFrame(box, "attention");
    kit.settleMarkers(root);
    assert.equal(yellowBadge.classList.contains("is-lower"), false);
  });

  it("keeps a refused write's red icon inside a red group", () => {
    const { kit } = loadKit();
    const list = kit.groupedList({});
    list.update([{ id: "g", title: "Broken", tone: "bad", rows: [{ id: "r", level: "problem", label: "A row" }] }]);
    list.setRowError("r", "The file is read-only.");
    const root = kit.el("div", null, list.node);
    kit.settleMarkers(root);
    const icon = find(find(root, "kit-row-status")[0], "codicon-error")[0];
    assert.ok(loud(icon), "the refusal keeps its icon");
  });
});

describe("one marker per status in every tab (host.js)", () => {
  it("settles after a tab's own redraw, and skips changes that only rewrite text", () => {
    const win = new FakeWindow();
    win.useFakeTimers();
    const doc = win.document;
    const screen = doc.createElement("div");
    screen.setAttribute("id", "screen");
    doc.body.appendChild(screen);
    win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
    // A stand-in observer: the test delivers the records a browser would.
    type Records = { type: string; addedNodes?: object[]; removedNodes?: object[] }[];
    const callbacks: ((records: Records) => void)[] = [];
    win.MutationObserver = class {
      constructor(callback: (records: Records) => void) { callbacks.push(callback); }
      observe(): void { /* records are delivered by hand */ }
      takeRecords(): Records { return []; }
    };
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
    const kit = win.SaropaKit as Kit;
    win.advance(0);
    let holder: FakeElement | null = null;
    (win.SaropaScreen as { register(id: string, impl: object): void }).register("overview", {
      mount: (node: FakeElement) => { holder = node; },
      update: () => undefined,
    });
    const send = (msg: object) => win.emit("message", JSON.parse(JSON.stringify(msg)));
    send({ type: "init", section: "audit", tabs: [{ id: "overview", label: "Overview", count: null }], active: "overview",
      frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings: kitStrings() });
    assert.equal(callbacks.length, 1, "the mounted panel is watched");
    // The tab redraws by itself (no state message): only the observer can settle it.
    holder!.replaceChildren(screenshotOne(kit).card);
    callbacks[0]([{ type: "childList", addedNodes: [{ nodeType: 3 }], removedNodes: [{ nodeType: 3 }] }]);
    assert.ok(stackedMarkers(holder!).length > 0, "a text rewrite does not walk the panel");
    callbacks[0]([{ type: "childList", addedNodes: [{ nodeType: 1 }], removedNodes: [] }]);
    assert.deepEqual(stackedMarkers(holder!), []);
  });

  it("settles a tab's redraw without the tab doing anything", () => {
    const win = new FakeWindow();
    win.useFakeTimers();
    const doc = win.document;
    const screen = doc.createElement("div");
    screen.setAttribute("id", "screen");
    doc.body.appendChild(screen);
    win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
    const kit = win.SaropaKit as Kit;
    win.advance(0);
    // A tab that draws the owner's first screenshot and never calls settleMarkers itself.
    let holder: FakeElement | null = null;
    (win.SaropaScreen as { register(id: string, impl: object): void }).register("overview", {
      mount: (node: FakeElement) => { holder = node; },
      update: () => { holder!.replaceChildren(screenshotOne(kit).card); },
    });
    const send = (msg: object) => win.emit("message", JSON.parse(JSON.stringify(msg)));
    send({ type: "init", section: "audit", tabs: [{ id: "overview", label: "Overview", count: null }], active: "overview",
      frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings: kitStrings() });
    send({ type: "tab", tab: "overview", state: {}, version: 1 });
    assert.ok(holder, "the tab mounted");
    assert.deepEqual(stackedMarkers(holder!), []);
  });
});
