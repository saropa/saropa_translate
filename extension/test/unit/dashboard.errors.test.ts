/*
 * Dashboard script failures (error audit G7 and G8): every handler, timer, promise and embedded-JSON read in
 * dashboard/js reports through kit.reportError (screens) or SaropaData.reportFailure (browser dashboard) and draws
 * the failure in its own card, leaving the action retryable. Scripts run in the fake DOM with fake timers.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts, settle } from "./fakeDom";
import { DASHBOARD } from "./helpers";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Api = Record<string, any>;

/** The screen scripts in screens.html order, so the template itself is what is tested. */
function screenScripts(): string[] {
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  return Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
}

/** The English catalogs of the kit (the failure sentences live there). */
function kitStrings(): Record<string, string> {
  return JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));
}

/** A screen loaded into the fake window; `posted` collects what the page sends to the extension. */
function loadScreen(): { win: FakeWindow; kit: Api; posted: Record<string, unknown>[]; screen: FakeElement;
  send(msg: Record<string, unknown>): void } {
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
  runScripts(win, screenScripts());
  const kit = win.SaropaKit as Api;
  (win.SaropaI18n as { setStrings(s: Record<string, string>): void }).setStrings(kitStrings());
  win.advance(0);
  return { win, kit, posted, screen, send: (m) => win.emit("message", JSON.parse(JSON.stringify(m))) };
}

/** The clientError messages the page sent, with their context. */
const reports = (posted: Record<string, unknown>[]) => posted.filter((m) => m.type === "clientError");

describe("kit.guard and kit.showError (G7, G8)", () => {
  it("reports a throw under its context, hands the report to onError and never throws", () => {
    const { kit, posted } = loadScreen();
    let seen: Api | null = null;
    const wrapped = kit.guard("test: handler", () => { throw new Error("boom\nsecond line"); }, (r: Api) => { seen = r; });
    assert.doesNotThrow(() => wrapped());
    assert.equal(seen!.message, "boom");
    assert.equal(seen!.context, "test: handler");
    const sent = reports(posted).filter((m) => m.context === "test: handler");
    assert.equal(sent.length, 1);
    assert.equal(sent[0].message, "boom");
  });

  it("returns the result of a function that works, and reports a rejected promise", async () => {
    const { kit, posted } = loadScreen();
    assert.equal(kit.guard("test: ok", () => 7)(), 7);
    await kit.guard("test: async", () => Promise.reject(new Error("late")))();
    await settle(2);
    assert.ok(reports(posted).some((m) => m.context === "test: async" && m.message === "late"));
  });

  it("draws the failure in the nearest card and replaces an older one instead of stacking", () => {
    const { win, kit, screen } = loadScreen();
    const doc = win.document;
    const card = doc.createElement("div");
    card.className = "kit-card";
    const inner = doc.createElement("span");
    card.appendChild(inner);
    screen.appendChild(card);
    kit.showError(inner, { message: "first" });
    kit.showError(inner, { message: "second" });
    const drawn = card.findAll((n: FakeElement) => n.classList.contains("kit-inline-error"));
    assert.equal(drawn.length, 1);
    assert.ok(drawn[0].textContent.includes("second"));
    // The sentence says what failed and what to do (style guide 7.11).
    assert.ok(drawn[0].textContent.includes("Press the button again"));
  });

  it("guardTick reports every failure but redraws the card only when the failure text changes", () => {
    const { win, kit, posted, screen } = loadScreen();
    const card = win.document.createElement("div");
    card.className = "kit-card";
    screen.appendChild(card);
    let message = "down";
    const tick = kit.guardTick("test: tick", () => { throw new Error(message); }, card);
    tick();
    const first = card.findAll((n: FakeElement) => n.classList.contains("kit-inline-error"))[0];
    tick();
    const same = card.findAll((n: FakeElement) => n.classList.contains("kit-inline-error"))[0];
    assert.equal(first, same, "the same failure was redrawn");
    message = "still down but different";
    tick();
    const next = card.findAll((n: FakeElement) => n.classList.contains("kit-inline-error"))[0];
    assert.notEqual(first, next);
    assert.equal(reports(posted).filter((m) => m.context === "test: tick").length, 3);
  });
});

describe("a button whose handler throws (G7)", () => {
  it("clears the busy look, shows the failure in its card and can be pressed again", () => {
    const { win, kit, posted, screen } = loadScreen();
    const card = win.document.createElement("div");
    card.className = "kit-card";
    let calls = 0;
    const button = kit.button({ label: "Save", kind: "primary", onClick: () => { calls += 1; throw new Error("disk full"); } });
    card.appendChild(button);
    screen.appendChild(card);
    button.click();
    assert.equal(button.getAttribute("aria-busy"), null, "left spinning");
    assert.ok(card.textContent.includes("disk full"), "the failure is not in the card");
    assert.ok(reports(posted).some((m) => m.context === "button Save" && m.message === "disk full"));
    // Retryable: a second press runs the handler again.
    button.click();
    assert.equal(calls, 2);
  });

  it("does the same for an icon button and for an async handler that rejects", async () => {
    const { win, kit, posted, screen } = loadScreen();
    const card = win.document.createElement("div");
    card.className = "kit-card";
    const icon = kit.iconButton("close", "Dismiss", () => { throw new Error("no icon action"); });
    const later = kit.button({ label: "Later", onClick: () => Promise.reject(new Error("rejected")) });
    card.appendChild(icon);
    card.appendChild(later);
    screen.appendChild(card);
    icon.click();
    later.click();
    await settle(2);
    assert.equal(later.getAttribute("aria-busy"), null);
    assert.ok(card.textContent.includes("rejected"));
    assert.ok(reports(posted).some((m) => m.context === "icon button Dismiss"));
    assert.ok(reports(posted).some((m) => m.context === "button Later"));
  });
});

describe("the host traps a tab script that fails (G8)", () => {
  it("draws a mount failure in the tab's own panel and reports it with the tab named", () => {
    const { win, posted, screen, send } = loadScreen();
    (win.SaropaScreen as { register(id: string, impl: object): void }).register("reports", {
      mount() { throw new Error("mount blew up"); },
      update() { /* never reached */ },
    });
    send({ type: "init", section: "audit", active: "reports", dev: false, features: {}, strings: kitStrings(),
      tabs: [{ id: "reports", label: "Reports", count: null }],
      frame: { project: { name: "p", folder: "D:\\p" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
    const panel = screen.findAll((n: FakeElement) => n.classList.contains("screen-panel"))[0];
    assert.ok(panel.textContent.includes("mount blew up"), "the panel says nothing");
    assert.ok(reports(posted).some((m) => m.context === "tab reports mount" && m.message === "mount blew up"));
  });

  it("a malformed message does not stop the next one", () => {
    const { win, posted, send } = loadScreen();
    // A tab message whose state makes the tab's update throw: reported, and the screen still answers later messages.
    (win.SaropaScreen as { register(id: string, impl: object): void }).register("reports", {
      mount() { /* fine */ },
      update() { throw new Error("bad state"); },
    });
    send({ type: "init", section: "audit", active: "reports", dev: false, features: {}, strings: kitStrings(),
      tabs: [{ id: "reports", label: "Reports", count: null }],
      frame: { project: { name: "p", folder: "D:\\p" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
    send({ type: "tab", tab: "reports", state: { any: 1 }, version: 1 });
    send({ type: "tab", tab: "reports", state: { any: 2 }, version: 2 });
    assert.equal(reports(posted).filter((m) => m.context === "tab reports update").length, 2);
  });
});

/** The browser dashboard's scripts (index.html order) in a fake window. */
function loadDashboard(): { win: FakeWindow; ui: Api; data: Api; hook: Record<string, unknown>[] } {
  const win = new FakeWindow();
  win.useFakeTimers();
  win.document.documentElement.setAttribute("lang", "en");
  const hook: Record<string, unknown>[] = [];
  win.saropaReportError = (r: Record<string, unknown>) => { hook.push(r); };
  runScripts(win, ["i18n.js", "data.js", "ui.js"].map((f) => path.join(DASHBOARD, "js", f)));
  const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings.en.json"), "utf8"));
  (win.SaropaI18n as { setStrings(s: Record<string, string>): void }).setStrings(strings);
  return { win, ui: win.SaropaUi as Api, data: win.SaropaData as Api, hook };
}

describe("the browser dashboard reports and draws its failures (G8)", () => {
  it("an embedded JSON block that is damaged is reported with its id and rethrown in plain words", () => {
    const { data, hook } = loadDashboard();
    const doc = { getElementById: (id: string) => (id === data.BUNDLE_ID ? { textContent: "{not json" } : null) };
    assert.throws(() => data.embeddedTransport(doc), /saropa-report-data is not valid JSON/);
    assert.ok(hook.some((r) => String(r.context).includes("saropa-report-data")));
  });

  it("a handler given to ui.el that throws shows the failure in its card and the page keeps working", () => {
    const { win, ui, hook } = loadDashboard();
    const section = ui.section("Card", [ui.button("Go", () => { throw new Error("nope"); })]);
    win.document.body.appendChild(section);
    const button = section.findAll((n: FakeElement) => n.tagName === "button")[0];
    assert.doesNotThrow(() => button.click());
    assert.ok(section.textContent.includes("This did not finish."));
    assert.ok(section.textContent.includes("nope"));
    assert.ok(hook.some((r) => String(r.context).startsWith("handler button click") && r.message === "nope"));
    // A second failure replaces the first; the card never stacks boxes.
    button.click();
    assert.equal(section.findAll((n: FakeElement) => n.classList.contains("ui-failure")).length, 1);
  });

  it("ui.guard turns a rejected promise into a failure box too", async () => {
    const { win, ui } = loadDashboard();
    const card = ui.el("section", { class: "card" }, [ui.el("span", { text: "x" })]);
    win.document.body.appendChild(card);
    await ui.guard("test: async", () => Promise.reject(new Error("later")), card.children[0])();
    await settle(2);
    assert.ok(card.textContent.includes("later"));
  });
});

describe("review fixes to the G7/G8 helpers", () => {
  it("guardTick draws a failure again after the tick recovered and then failed the same way", () => {
    const { win, kit, screen } = loadScreen();
    const card = win.document.createElement("div");
    card.className = "kit-card";
    screen.appendChild(card);
    let fail = true;
    const tick = kit.guardTick("test: recover", () => { if (fail) { throw new Error("down"); } }, card);
    const lines = () => card.findAll((n: FakeElement) => n.classList.contains("kit-inline-error")).length;
    tick();
    assert.equal(lines(), 1);
    // The card is redrawn by a good state (the line goes), the tick works once, then fails with the same words.
    card.findAll((n: FakeElement) => n.classList.contains("kit-inline-error")).forEach((n: FakeElement) => n.remove());
    fail = false;
    tick();
    fail = true;
    tick();
    assert.equal(lines(), 1, "the repeated failure after a recovery was never drawn");
  });

  it("a failure with no extension sink still reaches the console", () => {
    const { win, kit } = loadScreen();
    const logged: string[] = [];
    (win.console as { error: (m: string) => void }).error = (m: string) => { logged.push(m); };
    kit.setErrorSink(null);
    kit.reportError("test: no sink", new Error("nowhere to go"));
    assert.ok(logged.some((m) => m.includes("test: no sink") && m.includes("nowhere to go")), logged.join("|"));
  });

  it("a failure line drawn in a tab's panel by a bad update goes when the next update works", () => {
    const { win, send, screen } = loadScreen();
    let broken = true;
    (win.SaropaScreen as { register(id: string, impl: object): void }).register("reports", {
      mount() { /* fine */ },
      update() { if (broken) { throw new Error("bad state"); } },
    });
    send({ type: "init", section: "audit", active: "reports", dev: false, features: {}, strings: kitStrings(),
      tabs: [{ id: "reports", label: "Reports", count: null }],
      frame: { project: { name: "p", folder: "D:\\p" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
    send({ type: "tab", tab: "reports", state: { any: 1 }, version: 1 });
    const panel = screen.findAll((n: FakeElement) => n.classList.contains("screen-panel"))[0];
    assert.ok(panel.textContent.includes("bad state"));
    broken = false;
    send({ type: "tab", tab: "reports", state: { any: 2 }, version: 2 });
    assert.ok(!panel.textContent.includes("bad state"), "the old failure stayed on screen");
  });

  it("kit.optimistic puts a control back on the next state; a replaced control needs nothing", () => {
    const { win, kit, send, screen } = loadScreen();
    let node: FakeElement | null = null;
    (win.SaropaScreen as { register(id: string, impl: object): void }).register("reports", {
      mount(panel: FakeElement) {
        node = win.document.createElement("button");
        node.setAttribute("aria-checked", "true");
        panel.appendChild(node);
      },
      update() { /* nothing redrawn: the state did not change the control */ },
    });
    send({ type: "init", section: "audit", active: "reports", dev: false, features: {}, strings: kitStrings(),
      tabs: [{ id: "reports", label: "Reports", count: null }],
      frame: { project: { name: "p", folder: "D:\\p" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
    send({ type: "tab", tab: "reports", state: {}, version: 1 });
    node!.setAttribute("aria-checked", "false");
    kit.optimistic(node!, () => { node!.setAttribute("aria-checked", "true"); });
    send({ type: "tab", tab: "reports", state: {}, version: 2 });
    assert.equal(node!.getAttribute("aria-checked"), "true");
    assert.ok(screen.findAll((n: FakeElement) => n.classList.contains("is-optimistic")).length === 0);
  });

  it("a fold that showed a fact is countable again once a count replaces it", () => {
    const { kit } = loadScreen();
    const fold = kit.fold({ id: "t.f", title: "T", fact: "Draft", children: [] });
    assert.equal(fold.node.dataset.countless, "true");
    fold.update({ count: 4, countLabel: "4 items" });
    assert.equal(fold.node.dataset.countless, undefined);
    assert.equal(fold.node.dataset.pill, "shown");
  });
});
