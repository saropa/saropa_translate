/*
 * Check > For Translators (extension/src/screens/tabs/translators.ts and dashboard/js/screens/tabs/translators.js): the
 * manual tools that need someone who reads the language. The controller part checks what the tab lists and that it
 * forwards to the Problems handlers; the screen part draws its view model in the fake DOM and checks the messages each
 * click sends (contract C-B). Nothing runs.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { SECTION_TABS, visibleTabs } from "../../src/screens/protocol";
import { TABS, tabLabel } from "../../src/screens/registry";
import { controller, TranslatorsState, translatorsState } from "../../src/screens/tabs/translators";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES as FIXTURES_DIR } from "./helpers";
import { passed, rig } from "./problemsFixtures";

const NOW = new Date(2026, 10, 30, 14, 5, 0).getTime();

/** The translators view model from the project fixtures, as the screen is sent it (plain JSON). */
function model(over: Parameters<typeof rig>[0] = {}): TranslatorsState {
  return JSON.parse(JSON.stringify(translatorsState(rig(over).ctx)));
}

describe("For Translators: the controller", () => {
  it("is the last Check tab, with no count and no status of its own", () => {
    assert.deepEqual(visibleTabs("audit"), ["problems", "reports", "logs", "translators"]);
    assert.equal(SECTION_TABS.audit[SECTION_TABS.audit.length - 1], "translators");
    assert.equal(TABS[TABS.length - 1].id, "translators");
    const r = rig();
    assert.equal(controller.count(r.ctx), null);
    assert.equal(controller.level!(r.ctx), null);
    assert.equal(tabLabel("translators", (s: string) => s), "For Translators");
  });

  it("reads the same checks as Problems, so opening it scans nothing twice", async () => {
    const { controller: problems } = await import("../../src/screens/tabs/problems");
    assert.deepEqual(controller.checks, problems.checks);
    assert.deepEqual(controller.watches, problems.watches);
  });

  it("lists only the rows that offer a hand tool, and the main flow's row lists none of them", () => {
    const s = model();
    assert.ok(s.rows.length > 0);
    for (const row of s.rows) {
      assert.ok((row.translatorActions || []).length > 0, row.id);
      for (const tool of ["edit", "fine", "allowDiff", "glossary", "meaning"] as const) {
        assert.ok(!row.actions.includes(tool) || row.kind === "plural_held", `${row.id} offers ${tool} in the main flow`);
      }
    }
    // An unused text has no translation to judge: it is never listed here.
    assert.ok(!s.rows.some((r) => r.severity === "unused"));
  });

  it("forwards Edit to the Problems handler: one set run with the typed text, as a value", async () => {
    const r = rig({ outcome: (req) => (req.args[0] === "set" ? { json: { schema: "set.v1", backup_run: "set-r1", summary: "Wrote." } } : {}) });
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "-Hallo {name}" }, r.ctx);
    assert.deepEqual(r.runs[0].args, ["set", "--resource", "lib/l10n/app_de.arb", "--json", "--", "my_app", "greetingName", "de", "-Hallo {name}"]);
  });

  it("refuses an op that is not a hand tool, with a visible answer and no run", async () => {
    const r = rig();
    const lines: string[] = [];
    (r.ctx as { notice?: (line: string) => void }).notice = (line) => { lines.push(line); };
    await controller.handle("fix", { ids: ["p-d68b22b2b420118f"] }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(lines.length, 1);
    assert.match(lines[0], /Use the \[Problems tab\]\(tab:problems\)/);
  });

  it("the refusal line carries an Open Problems button (no warning without its fix)", async () => {
    const r = rig();
    const fixes: unknown[] = [];
    (r.ctx as { notice?: (line: string, fix?: unknown) => void }).notice = (_line, fix) => { fixes.push(fix); };
    await controller.handle("fix", { ids: [] }, r.ctx);
    assert.deepEqual(fixes, [{ label: "Open Problems", tab: "problems" }]);
  });

  it("declares every moved control, so the inventory finds each one on this tab", () => {
    const labels = controller.controls.map((c) => c.label);
    for (const label of ["Edit", "It's Fine", "Allow This Difference", "Add to Glossary", "Check Meaning with Model", "Allow Changes"]) {
      assert.ok(labels.includes(label), label);
    }
  });
});

// ---- the screen ------------------------------------------------------------------------------------------------------

/** Every screen string fragment, merged as the extension merges them. */
function strings(): Record<string, string> {
  const dir = path.join(DASHBOARD, "strings");
  return Object.assign({}, ...fs.readdirSync(dir).filter((f) => f.endsWith(".en.json"))
    .map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"))));
}

/** The scripts screens.html loads, in its order. */
function scripts(): string[] {
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  return Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
}

/** True when nothing between el and the document hides it. */
function shown(el: FakeElement): boolean {
  let at: FakeElement | null = el;
  while (at) {
    // A button made for a menu is not drawn in the row (kit.rowMenu).
    if (at.hidden || (at.classList && at.classList.contains("kit-tucked"))) { return false; }
    at = at.parentNode;
  }
  return true;
}

/** Shown buttons whose text is exactly label. */
function buttons(node: FakeElement, label: string): FakeElement[] {
  return node.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el));
}

/** Choose a tool of a row's "..." menu by its words (every tool but the row's first is in it). */
function pick(s: { win: FakeWindow }, r: FakeElement, label: string): void {
  r.findAll((el) => el.classList.contains("kit-menu-button"))[0].click();
  s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item") && el.textContent === label)[0].click();
}

/** Open every closed language section, as the person's click on its header does. */
function openLanguages(node: FakeElement): void {
  node.findAll((el) => el.classList.contains("tr-group") && !el.hasAttribute("open"))
    .forEach((el) => el.findAll((e) => e.tagName === "summary")[0].fire("click"));
}

/** A loaded Check screen showing For Translators, and helpers to drive it. */
function screen() {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  let saved: unknown = undefined;
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => saved, setState: (s: unknown) => { saved = s; } });
  runScripts(win, scripts());
  (win.SaropaKit as { setNow(fn: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "translators", dev: false, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: "problems", label: "Problems", count: 9 }, { id: "reports", label: "Reports", count: null },
      { id: "logs", label: "Logs", count: null }, { id: "translators", label: "For Translators", count: null }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  let version = 0;
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "translators")[0];
  return {
    win, posted, panel,
    show(state: TranslatorsState | Record<string, unknown>, confirm: unknown = null) {
      version += 1;
      send({ type: "tab", tab: "translators", version, state: { ...state, confirm } });
    },
    ops: () => posted.filter((m) => m.type === "op"),
  };
}

/** One row's list item by id. */
function row(node: FakeElement, id: string): FakeElement {
  const found = node.findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === id)[0];
  assert.ok(found, "no row " + id);
  return found;
}

describe("For Translators: the screen", () => {
  /** The view model with the settings catalog read (labels and (i) texts of D4, D5 and C2). */
  function withSettings(): TranslatorsState {
    const view = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, "screens", "settings.ok.json"), "utf8"));
    return model({ checks: { settings: passed("settings", { view, history: null, projects: null }) } });
  }

  it("says once who the page is for, and lists the rows grouped by language with the hand tools", () => {
    const s = screen();
    s.show(model());
    assert.ok(s.panel().textContent.includes("For people who read the language. Most projects do not need this page."));
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    // One tool on the row, the others in its menu (screen density).
    assert.equal(buttons(r, "Edit").length, 1);
    for (const label of ["It's Fine", "Allow This Difference", "Add to Glossary", "Check Meaning with Model"]) { assert.equal(buttons(r, label).length, 0, label); }
    r.findAll((el) => el.classList.contains("kit-menu-button"))[0].click();
    assert.deepEqual(s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item")).map((el) => el.textContent),
      ["It's Fine", "Allow This Difference", "Add to Glossary", "Check Meaning with Model", "lib/l10n/app_de.arb:5", "Copy Path"]);
    assert.ok(s.panel().findAll((el) => el.tagName === "summary" && /^German\d+/.test(el.textContent)).length > 0);
  });

  it("Edit opens a field that survives a redraw and Save sends the typed text", () => {
    const s = screen();
    const m = model();
    s.show(m);
    buttons(row(s.panel(), "p-07a8a3536d3d47fe"), "Edit")[0].click();
    const input = row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.tagName === "textarea")[0];
    assert.equal(input.value, "Hallo");
    input.value = "Hallo {name}";
    input.dispatch("input");
    s.show(m);
    const again = row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.tagName === "textarea")[0];
    assert.equal(again.value, "Hallo {name}");
    buttons(row(s.panel(), "p-07a8a3536d3d47fe"), "Save Text")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "translators", op: "edit", args: { id: "p-07a8a3536d3d47fe", value: "Hallo {name}" } });
  });

  it("It's Fine asks why from a list with a default, then sends the reason", () => {
    const s = screen();
    s.show(model());
    pick(s, row(s.panel(), "p-07a8a3536d3d47fe"), "It's Fine");
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("Why is it fine?"));
    const radios = r.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "radio");
    assert.equal(radios.length, 4);
    radios[1].checked = true;
    radios[1].dispatch("change");
    buttons(r, "Mark as Fine")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { ids: ["p-07a8a3536d3d47fe"], reason: "name" });
  });

  it("Allow This Difference opens a bar with a reason box, keeps typed text across a redraw, and sends the reason", () => {
    const s = screen();
    s.show(withSettings());
    pick(s, row(s.panel(), "p-07a8a3536d3d47fe"), "Allow This Difference");
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("Allowed differences in length"));
    assert.ok(r.textContent.includes("until you save it to the project"));
    const box = r.findAll((el) => el.tagName === "input" && el.classList.contains("pr-bar-input"))[0];
    box.value = "No name in German";
    box.dispatch("input");
    s.show(withSettings());
    const again = row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.tagName === "input" && el.classList.contains("pr-bar-input"))[0];
    assert.equal(again.value, "No name in German");
    buttons(row(s.panel(), "p-07a8a3536d3d47fe"), "Allow This Difference").pop()!.click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "translators", op: "allowDiff", args: { id: "p-07a8a3536d3d47fe", reason: "No name in German" } });
  });

  it("a same-as-English row asks for no reason", () => {
    const s = screen();
    s.show(model());
    pick(s, row(s.panel(), "p-395ab343889d3764"), "Allow This Difference");
    const r = row(s.panel(), "p-395ab343889d3764");
    assert.ok(r.textContent.includes("Allowed to match English"));
    assert.equal(r.findAll((el) => el.classList.contains("pr-bar-input")).length, 0);
    buttons(r, "Allow This Difference").pop()!.click();
    assert.deepEqual(s.ops().pop()!.args, { id: "p-395ab343889d3764" });
  });

  it("Add to Glossary prefills the English and the translation, and sends both", () => {
    const s = screen();
    s.show(withSettings());
    pick(s, row(s.panel(), "p-07a8a3536d3d47fe"), "Add to Glossary");
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    const boxes = r.findAll((el) => el.tagName === "input" && el.classList.contains("pr-bar-input"));
    assert.deepEqual(boxes.map((b) => b.value), ["Hello {name}", "Hallo"]);
    assert.equal(boxes[1].getAttribute("lang"), "de");
    boxes[0].value = "Hello";
    boxes[0].dispatch("input");
    buttons(r, "Add to Glossary").pop()!.click();
    assert.deepEqual(s.ops().pop()!.args, { id: "p-07a8a3536d3d47fe", term: "Hello", translation: "Hallo" });
  });

  it("Check Meaning with Model sends its op for the row", () => {
    const s = screen();
    s.show(model());
    pick(s, row(s.panel(), "p-07a8a3536d3d47fe"), "Check Meaning with Model");
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "translators", op: "meaning", args: { ids: ["p-07a8a3536d3d47fe"] } });
  });

  it("Mark N as Fine: select all, then one button names the number and sends every ticked row", () => {
    const s = screen();
    const m = model();
    s.show(m);
    openLanguages(s.panel());
    buttons(s.panel(), "Select All Shown")[0].click();
    const fineRows = m.rows.filter((r) => (r.translatorActions || []).includes("fine"));
    assert.ok(fineRows.length > 1);
    const mark = s.panel().findAll((el) => el.tagName === "button" && /^Mark [\d,]+ as Fine$/.test(el.textContent) && shown(el))[0];
    assert.ok(mark, "the bulk button names the number");
    assert.equal(mark.textContent, `Mark ${fineRows.length} as Fine`);
    mark.click();
    const sent = s.ops().pop()!;
    assert.equal(sent.op, "fine");
    assert.deepEqual((sent.args as { ids: string[] }).ids.slice().sort(), fineRows.map((r) => r.id).sort());
  });

  it("Select All Shown covers open languages only, and is absent while every language is closed", () => {
    const s = screen();
    const m = model();
    s.show(m);
    assert.equal(buttons(s.panel(), "Select All Shown").length, 0);
    const german = s.panel().findAll((el) => el.tagName === "summary" && el.textContent.startsWith("German"))[0];
    german.fire("click");
    buttons(s.panel(), "Select All Shown")[0].click();
    const fine = m.rows.filter((r) => r.locale === "de" && (r.translatorActions || []).includes("fine"));
    assert.ok(buttons(s.panel(), `Mark ${fine.length} as Fine`).length === 1, "only the open language's rows are ticked");
  });

  it("Select All Shown ticks only the drawn rows: 400 rows, 50 drawn, 50 ticked", () => {
    const s = screen();
    const m = model();
    const template = m.rows.filter((r) => (r.translatorActions || []).includes("fine"))[0];
    // 400 rows of one language that all offer It's Fine; only the first PAGE (50) are built.
    const rows = Array.from({ length: 400 }, (_v, i) => ({ ...template, id: `bulk-${i}`, key: `key${i}` }));
    s.show({ ...m, rows });
    openLanguages(s.panel());
    buttons(s.panel(), "Select All Shown")[0].click();
    const mark = s.panel().findAll((el) => el.tagName === "button" && /^Mark [\d,]+ as Fine$/.test(el.textContent) && shown(el))[0];
    assert.equal(mark.textContent, "Mark 50 as Fine");
    mark.click();
    const ids = (s.ops().pop()!.args as { ids: string[] }).ids;
    assert.deepEqual(ids.slice().sort(), rows.slice(0, 50).map((r) => r.id).sort());
  });

  it("a row error says what failed, why, what to do, and has a button that reopens the tool", () => {
    const s = screen();
    const m = model();
    s.show({ ...m, errors: { "p-07a8a3536d3d47fe": "The value is not valid for this op." } });
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("This change was not saved."));
    assert.ok(r.textContent.includes("The value is not valid for this op."));
    assert.ok(r.textContent.includes("The button reopens the tool that failed on this row."));
    // The op that failed is unknown here (nothing was sent from this window), so the first offered tool is reopened.
    buttons(r, "Reopen Edit")[0].click();
    assert.equal(row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.tagName === "textarea").length, 1);
  });

  it("a failed It's Fine reopens It's Fine, not Edit, and says it reopens rather than retries", () => {
    const s = screen();
    const m = model();
    const target = m.rows.find((r) => (r.translatorActions || []).includes("fine") && (r.translatorActions || []).includes("edit"))!;
    s.show(m);
    // Opening the tool is what the person did last on this row.
    pick(s, row(s.panel(), target.id), "It's Fine");
    s.show({ ...m, errors: { [target.id]: "The choice was refused." } });
    const r = row(s.panel(), target.id);
    assert.equal(buttons(r, "Reopen Edit").length, 0, "Edit is not the tool that failed");
    assert.equal(buttons(r, "Try Again").length, 0, "a reopened form is not a retry of the write");
    buttons(r, "Reopen It's Fine")[0].click();
    assert.equal(row(s.panel(), target.id).findAll((el) => el.tagName === "textarea").length, 0, "no edit field opened");
  });

  it("a row error with no tool offered says what to do and where, with no button", () => {
    const s = screen();
    const m = model();
    const bare = { ...m.rows[0], translatorActions: [] };
    s.show({ ...m, rows: [bare, ...m.rows.slice(1)], errors: { [bare.id]: "The value is not valid for this op." } });
    const r = row(s.panel(), bare.id);
    assert.ok(r.textContent.includes("No tool is offered for this row now. Open the Problems tab and fix this text there."));
    assert.equal(buttons(r, "Try Again").length + buttons(r, "Reopen Edit").length, 0);
  });

  it("a refused write says why in its row and the row keeps its tools; a notice with Allow Changes carries the button", () => {
    const s = screen();
    const m = model();
    s.show({ ...m, errors: { "p-07a8a3536d3d47fe": "The value is not valid for this op." },
      notice: { tone: "warn", text: "Changes are not allowed in this project yet. Use Allow Changes.", approve: true, approveToken: "tok-1",
        anchor: "row:p-07a8a3536d3d47fe" } });
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("The value is not valid for this op."));
    assert.equal(buttons(r, "Edit").length, 1);
    assert.equal(buttons(r, "Allow Changes").length, 1, "the warning has its fix in the same card");
    buttons(r, "Allow Changes")[0].click();
    assert.ok(s.posted.some((p) => p.type === "confirm" && p.tab === "translators"));
  });

  it("an out-of-date window shows Reload Window beside its sentence,", () => {
    const s = screen();
    s.show({ ...model(), outdated: { text: "This window is older than the installed version." } });
    assert.equal(buttons(s.panel(), "Reload Window").length, 1);
  });

  it("nothing to judge is one neutral sentence, with no warning", () => {
    const s = screen();
    s.show({ ...model(), rows: [] });
    assert.ok(s.panel().textContent.includes("No text here needs a person who reads the language."));
  });

  it("every string the tab names is in the catalog", () => {
    const source = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", "translators.js"), "utf8");
    const catalog = strings();
    const literal = [...source.matchAll(/"((?:problems|translators|kit)\.[a-z_.]+[a-z_])"/g)].map((m) => m[1]);
    const missing = literal.filter((k) => !(k in catalog) && !(`${k}.one` in catalog && `${k}.other` in catalog));
    assert.deepEqual(missing, []);
  });
});
