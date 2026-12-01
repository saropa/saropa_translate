/*
 * Audit > Issues, screen side (dashboard/js/screens/tabs/issues.js): the view model the controller makes
 * from the contract fixtures, drawn in the fake DOM in screens.html order. Clicks are checked by the
 * messages the screen sends (contract C-B); nothing runs.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult } from "../../src/checks/types";
import { IssuesState } from "../../src/screens/tabs/issuesModel";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { AT, fixture, issuesRig, passed } from "./issuesFixtures";

const NOW = new Date(2026, 11, 1, 14, 5, 0).getTime();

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

/** A loaded Audit screen showing Issues, and helpers to drive it. */
function screen(dev = false) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  let saved: unknown = undefined;
  // The host's warnings (two primary buttons, a failed draw) land in the fake window's list.
  const warnings = win.warnings;
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => saved, setState: (s: unknown) => { saved = s; } });
  runScripts(win, scripts());
  (win.SaropaKit as { setNow(fn: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "issues", dev, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: "overview", label: "Overview", count: null }, { id: "problems", label: "Problems", count: 9 },
      { id: "issues", label: "Issues", count: 3 }, { id: "reports", label: "Reports", count: null }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  let version = 0;
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "issues")[0];
  return {
    win, posted, panel, warnings,
    show(state: IssuesState | Record<string, unknown>, confirm: unknown = null) {
      version += 1;
      send({ type: "tab", tab: "issues", version, state: { ...state, confirm } });
    },
    ops: () => posted.filter((m) => m.type === "op"),
  };
}

/** The controller's view model from the fixtures. */
function model(over: Parameters<typeof issuesRig>[0] = {}): IssuesState {
  return JSON.parse(JSON.stringify(issuesRig(over).state()));
}

/** True when nothing between el and the document hides it. */
function shown(el: FakeElement): boolean {
  let at: FakeElement | null = el;
  while (at) {
    if (at.hidden) { return false; }
    at = at.parentNode;
  }
  return true;
}

/** Shown buttons whose text is exactly label. */
function buttons(node: FakeElement, label: string): FakeElement[] {
  return node.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el));
}

/** The shown issue rows' numbers, in list order. */
function rowNumbers(node: FakeElement): number[] {
  return node.findAll((el) => el.tagName === "button" && el.classList.contains("is-row") && shown(el))
    .map((el) => Number(el.getAttribute("data-number")));
}

/** The visible primary buttons' labels. */
function primaries(node: FakeElement): string[] {
  return node.findAll((el) => el.tagName === "button" && el.classList.contains("btn-primary") && shown(el)).map((b) => b.textContent);
}

describe("Issues screen", () => {
  it("before the first read: the first-check skeleton", () => {
    const s = screen();
    s.show(model({ checks: { issues: null } }));
    assert.ok(s.panel().textContent.includes("Checking for the first time"));
    assert.deepEqual(rowNumbers(s.panel()), []);
  });

  it("attention: a red summary, the open issues grouped by kind, and the picked issue's one next step", () => {
    const s = screen();
    s.show(model());
    const text = s.panel().textContent;
    assert.ok(text.includes("3 broken issues open"));
    // Grouped by kind in the fixed order: texts, settings, unused, manual.
    assert.deepEqual(rowNumbers(s.panel()), [2, 4, 3, 1, 5, 6]);
    assert.ok(text.includes("Placeholder changed in German"), "titles are worded by the screen");
    assert.ok(text.includes("Back again"), "a reopened issue says so");
    // Issue 1 (a project setting) is picked: its sentence and its one primary button.
    assert.ok(text.includes("Correct the project setting"));
    assert.deepEqual(primaries(s.panel()), ["Open Project Settings"]);
    assert.equal(s.warnings.filter((w) => /primary/.test(w)).length, 0);
  });

  it("the status segment, language, kind and search filter at once; an empty result offers Clear Filters", () => {
    const s = screen();
    s.show(model());
    const chip = (label: string) => s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith(label))[0];
    chip("Back Again").click();
    assert.deepEqual(rowNumbers(s.panel()), [2]);
    chip("Fixed").click();
    assert.deepEqual(rowNumbers(s.panel()), []);
    assert.ok(s.panel().textContent.includes("No issues match these filters."));
    buttons(s.panel(), "Clear Filters")[0].click();
    assert.equal(rowNumbers(s.panel()).length, 6);
    const search = s.panel().findAll((el) => el.tagName === "input" && el.classList.contains("is-search"))[0];
    search.value = "bye";
    search.fire("input");
    assert.deepEqual(rowNumbers(s.panel()), [6]);
  });

  it("picking a row marks it at once and asks for its history", () => {
    const s = screen();
    s.show(model());
    const row = s.panel().findAll((el) => el.tagName === "button" && el.getAttribute("data-number") === "4")[0];
    row.click();
    assert.ok(row.classList.contains("is-picked"));
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "select", args: { number: 4 } });
  });

  it("a hand-made issue offers Fix in Problems and Mark Fixed, and its note can be saved", () => {
    const s = screen();
    const r = issuesRig();
    r.ctx.memory.selected = 6;
    s.show(JSON.parse(JSON.stringify(r.state())));
    assert.deepEqual(primaries(s.panel()), ["Fix in Problems"]);
    buttons(s.panel(), "Mark Fixed")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "close", args: { number: 6 } });
    const area = s.panel().findAll((el) => el.tagName === "textarea" && el.getAttribute("aria-label") === "Note for this issue")[0];
    area.value = "Too stiff";
    area.fire("input");
    buttons(s.panel(), "Save Note")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "note", args: { number: 6, text: "Too stiff" } });
  });

  it("Mark Fixed's question appears inside the detail card, in place of the button", () => {
    const s = screen();
    const r = issuesRig();
    r.ctx.memory.selected = 6;
    r.ctx.memory.pending = "close";
    s.show(JSON.parse(JSON.stringify(r.state())), { id: "c1", text: "Mark issue 6 as fixed?", action: "Mark Fixed", anchor: "detail" });
    const slotNode = s.panel().findAll((el) => el.classList.contains("run-slot") && el.getAttribute("data-anchor") === "detail")[0];
    assert.ok(slotNode.textContent.includes("Mark issue 6 as fixed?"));
    assert.deepEqual(primaries(s.panel()), ["Mark Fixed"], "the question's action is the one primary while it is open");
  });

  it("the sync failure line carries its fix inside the summary card", () => {
    const s = screen();
    s.show(model({ checks: { project: passed("project", fixture("project-check.issues-error.json")) } }));
    assert.ok(s.panel().textContent.includes("The list was not updated after the last check."));
    buttons(s.panel(), "Update Issue List")[0].click();
    assert.equal(s.ops().pop()!.op, "sync");
  });

  it("a damaged record: the failure with Update Issue List, the last good list below it", () => {
    const failed: CheckResult = { kind: "issues", at: "2026-12-01T10:00:00.000Z", ok: false, data: null,
      lastGood: { at: AT, data: fixture("issues.ok.json") }, error: { line: "The issue database cannot be read.", log: "L.log" } };
    const s = screen();
    s.show(model({ checks: { issues: failed } }));
    const text = s.panel().textContent;
    assert.ok(text.includes("The issue database cannot be read."));
    assert.ok(text.includes("Last good list"));
    assert.equal(rowNumbers(s.panel()).length, 6);
    buttons(s.panel(), "Update Issue List")[0].click();
    assert.equal(s.ops().pop()!.op, "sync");
  });

  it("not available: one card with its way out", () => {
    const s = screen();
    s.show(model({ project: null }));
    buttons(s.panel(), "Open Folder")[0].click();
    assert.deepEqual(s.posted.filter((m) => m.type === "command").pop(), { type: "command", command: "vscode.openFolder" });
  });

  it("success: a green summary and nothing picked", () => {
    const s = screen();
    s.show(model({ checks: { issues: passed("issues", fixture("issues.empty.json")) } }));
    const text = s.panel().textContent;
    assert.ok(text.includes("No open issues"));
    assert.ok(text.includes("No issues recorded yet."));
    assert.deepEqual(primaries(s.panel()), []);
  });

  it("the summary card draws the trend inside itself: bars up for opened, down for fixed, the totals in words", () => {
    const s = screen();
    s.show(model());
    const words = "8 opened, 3 fixed in the last 3 checks that changed this list";
    const svgs = s.panel().findAll((el) => el.tagName === "svg" && el.classList.contains("is-trend-svg"));
    assert.equal(svgs.length, 1);
    // The chart's accessible name is the same sentence shown under it (style guide 6.3: a text alternative).
    assert.equal(svgs[0].getAttribute("role"), "img");
    assert.equal(svgs[0].getAttribute("aria-label"), words);
    assert.ok(s.panel().findAll((el) => el.classList.contains("is-trend-words") && el.textContent === words).length === 1);
    // Three checks: three opened bars; the first check fixed nothing, so two fixed bars.
    assert.equal(svgs[0].findAll((el) => el.classList.contains("is-trend-opened")).length, 3);
    assert.equal(svgs[0].findAll((el) => el.classList.contains("is-trend-fixed")).length, 2);
    // Inside the summary card, with no box or status marker of its own.
    const card = s.panel().findAll((el) => el.tagName === "section" && el.getAttribute("aria-label") === "Issues in this project")[0];
    assert.ok(card.findAll((el) => el === svgs[0]).length === 1);
    assert.equal(svgs[0].parentNode!.classList.contains("is-card"), false);
    assert.equal(svgs[0].parentNode!.findAll((el) => el.classList.contains("kit-status")).length, 0);
  });

  it("fewer than two checks: one plain line instead of the trend", () => {
    const s = screen();
    s.show(model({ checks: { issues: passed("issues", fixture("issues.empty.json")) } }));
    assert.ok(s.panel().textContent.includes("A trend appears after two checks that change this list."));
    assert.equal(s.panel().findAll((el) => el.tagName === "svg" && el.classList.contains("is-trend-svg")).length, 0);
  });

  it("Report an Issue sends what was typed, with the language file filled in for the language", () => {
    const s = screen();
    s.show(model());
    const inputs = s.panel().findAll((el) => (el.tagName === "input" || el.tagName === "select" || el.tagName === "textarea") && Boolean(el.getAttribute("aria-label")));
    const field = (label: string) => inputs.find((el) => el.getAttribute("aria-label") === label)!;
    const language = field("Language");
    language.value = "de";
    language.fire("change");
    assert.equal(field("Translation file").value, "lib/l10n/app_de.arb");
    field("Text name").value = "bye";
    field("What is wrong").value = "Too formal";
    s.panel().findAll((el) => el.tagName === "button" && el.textContent === "Report Issue")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "add",
      args: { locale: "de", file: "lib/l10n/app_de.arb", key: "bye", title: "Too formal", note: "" } });
  });

  it("developer card: the reported bugs with Close Fixed Reports, only for developers", () => {
    const plain = screen();
    plain.show(model());
    assert.ok(!plain.panel().textContent.includes("Reported bugs"));
    const s = screen(true);
    const m = model({ dev: true });
    m.qa!.rows[0].tool = "resolved";
    m.qa!.closable = 1;
    s.show(m);
    const text = s.panel().textContent;
    assert.ok(text.includes("Reported bugs (developer)"));
    assert.ok(text.includes("Commit checks never run"));
    s.panel().findAll((el) => el.tagName === "button" && el.textContent === "Close 1 Fixed Report")[0].click();
    assert.equal(s.ops().pop()!.op, "qaClose");
    s.panel().findAll((el) => el.tagName === "button" && el.textContent === "Open Report")[0].click();
    assert.equal((s.posted.filter((x) => x.type === "openRef").pop() as { ref: string }).ref, m.qa!.rows[0].ref);
  });

  /** The level class of the status badge inside the first note line whose text includes `words`. */
  function noteLevel(node: FakeElement, words: string): string | null {
    const note = node.findAll((el) => el.classList.contains("is-note") && el.textContent.includes(words))[0];
    if (!note) { return null; }
    const badge = note.findAll((el) => el.classList.contains("kit-status"))[0];
    return ["ok", "attention", "problem", "neutral"].find((l) => badge.classList.contains("level-" + l)) || null;
  }

  // UI_STYLE_GUIDE 7.11: no warning without its fix.
  it("7.11: refused and gone notes are neutral; a failed change says how to retry", () => {
    const s = screen();
    const m = model();
    m.notes.detail = { code: "refused", text: "This issue closes by itself." };
    s.show(m);
    assert.equal(noteLevel(s.panel(), "closes by itself"), "neutral", "nothing clears a refusal, so no warning marker");
    const g = model();
    g.notes.detail = { code: "gone" };
    s.show(g);
    assert.equal(noteLevel(s.panel(), "no longer on the list"), "neutral");
    const f = model();
    f.notes.detail = { code: "failed", text: "The tool stopped." };
    s.show(f);
    assert.equal(noteLevel(s.panel(), "The tool stopped."), "problem");
    assert.ok(s.panel().textContent.includes("Press the same button to try again"), "the failure names its fix");
  });

  it("7.11: warning rows say where the fix is; a list of only ignored issues has no such line", () => {
    const s = screen();
    s.show(model());
    assert.ok(s.panel().textContent.includes("Pick an issue to see what to fix and the button that does it."));
    assert.ok(s.panel().textContent.includes("in the list below"), "the summary points at the list");
    const done = screen();
    // Only an ignored (neutral) issue: nothing warns, so no hint is drawn (the Ignored segment shows it).
    const quiet = model();
    // The Ignored segment shows only ignored rows, which are neutral.
    quiet.issues.forEach((r) => { r.status = "ignored"; });
    done.show(quiet);
    done.panel().findAll((el) => el.tagName === "button" && el.textContent.startsWith("Ignored"))[0]?.click();
    assert.ok(!done.panel().textContent.includes("what to fix and the button that does it"));
  });

  it("7.11: reports with no check yet or no automatic check are neutral, not warnings", () => {
    const s = screen(true);
    const m = model({ dev: true });
    m.qa!.rows[0].tool = "not_audited";
    if (m.qa!.rows[1]) { m.qa!.rows[1].tool = "no_check"; }
    s.show(m);
    const pills = s.panel().findAll((el) => el.classList.contains("kit-status") && /Not checked yet|No automatic check/.test(el.textContent));
    assert.ok(pills.length >= 1);
    pills.forEach((p) => assert.ok(p.classList.contains("level-neutral"), "no warning level without a fix"));
    assert.ok(s.panel().textContent.includes("Open Report shows what to fix"));
  });

  it("Ignored has its own segment; Open leaves ignored issues out", () => {
    const s = screen();
    s.show(model({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } }));
    assert.deepEqual(rowNumbers(s.panel()), [3]);
    const chip = (label: string) => s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith(label))[0];
    chip("Ignored").click();
    assert.deepEqual(rowNumbers(s.panel()), [4]);
    chip("All").click();
    assert.deepEqual(rowNumbers(s.panel()), [3, 4]);
  });

  it("Ignore opens an inline reason field; Ignore Issue sends the reason, Cancel closes the field", () => {
    const s = screen();
    s.show(model({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } }));
    const reason = () => s.panel().findAll((el) => el.tagName === "input" && el.getAttribute("aria-label") === "Why ignore this issue" && shown(el))[0];
    assert.equal(reason(), undefined, "the field is hidden until Ignore is clicked");
    buttons(s.panel(), "Ignore")[0].click();
    reason().value = "Brand name";
    reason().fire("input");
    buttons(s.panel(), "Ignore Issue")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "ignore", args: { number: 3, reason: "Brand name" } });
    buttons(s.panel(), "Cancel")[0].click();
    assert.equal(reason(), undefined);
    assert.equal(buttons(s.panel(), "Ignore").length, 1);
  });

  it("after Ignore went through and was undone, the reason field does not reopen by itself", () => {
    const s = screen();
    const open = model({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } });
    s.show(open);
    buttons(s.panel(), "Ignore")[0].click();
    const field = () => s.panel().findAll((el) => el.tagName === "input" && el.getAttribute("aria-label") === "Why ignore this issue" && shown(el))[0];
    field().value = "Brand name";
    field().fire("input");
    // The tool ignored issue 3: its card now offers Stop Ignoring, not the field.
    const ignored = JSON.parse(JSON.stringify(open)) as IssuesState;
    ignored.issues.find((i) => i.number === 3)!.status = "ignored";
    Object.assign(ignored.detail!, { status: "ignored", canIgnore: false, canUnignore: true, next: { kind: "ignored" } });
    s.show(ignored);
    assert.equal(field(), undefined);
    // Stop Ignoring went through: back to the plain Ignore button, the old reason gone.
    s.show(open);
    assert.equal(field(), undefined);
    buttons(s.panel(), "Ignore")[0].click();
    assert.equal(field().value, "");
  });

  it("an ignored issue's card: neutral status, its reason, and Stop Ignoring", () => {
    const s = screen();
    const r = issuesRig({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } });
    r.ctx.memory.selected = 4;
    s.show(JSON.parse(JSON.stringify(r.state())));
    const text = s.panel().textContent;
    assert.ok(text.includes("Placeholder renamed on purpose for German grammar"));
    assert.ok(text.includes("Ignored on purpose."));
    assert.equal(buttons(s.panel(), "Ignore").length, 0);
    assert.equal(buttons(s.panel(), "Fix in Problems").length, 0, "no fix pushed for an accepted issue");
    const card = s.panel().findAll((el) => el.getAttribute("data-anchor") === "detail-card")[0];
    assert.ok(card.classList.contains("level-neutral"));
    buttons(s.panel(), "Stop Ignoring")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "unignore", args: { number: 4 } });
  });
});
