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
import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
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
    tabs: [{ id: "problems", label: "Problems", count: 9 },
      { id: "issues", label: "Issues", count: 3 }, { id: "reports", label: "Reports", count: null }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  let version = 0;
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "issues")[0];
  return {
    win, posted, panel, warnings, send,
    /** The screen reader line of the frame. */
    live: () => root.findAll((el) => el.classList.contains("sr-only") && el.getAttribute("role") === "status")[0],
    // Groups start closed; most tests are about the cards inside, so they are opened as a person would,
    // unless the test asks for the screen as it first appears.
    show(state: IssuesState | Record<string, unknown>, confirm: unknown = null, closed = false) {
      version += 1;
      send({ type: "tab", tab: "issues", version, state: { ...state, confirm } });
      if (!closed) {
        panel().findAll((el) => el.classList.contains("kit-group-toggle") && el.getAttribute("aria-expanded") !== "true")
          .forEach((el) => el.click());
      }
      // Rows and groups that left slide out before they go.
      win.advance(1000);
    },
    ops: () => posted.filter((m) => m.type === "op"),
  };
}

/** The controller's view model from the fixtures, with the named issues opened. */
function model(over: Parameters<typeof issuesRig>[0] = {}, open: number[] = []): IssuesState {
  const r = issuesRig(over);
  r.ctx.memory.open = open;
  return JSON.parse(JSON.stringify(r.state()));
}

/** The fixture list with one issue rewritten, as the check result of the rig. */
function listWith(number: number, over: Record<string, unknown>): CheckResult {
  const doc = fixture("issues.ok.json") as { issues: { number: number }[] };
  return passed("issues", { ...doc, issues: doc.issues.map((i) => (i.number === number ? { ...i, ...over } : i)) }) as CheckResult;
}

/** The expander of one issue. */
function item(node: FakeElement, number: number): FakeElement {
  return node.findAll((el) => el.tagName === "details" && el.getAttribute("data-number") === String(number))[0];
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
  return node.findAll((el) => el.tagName === "summary" && el.classList.contains("is-row") && shown(el))
    .map((el) => Number(el.parentNode!.getAttribute("data-number")));
}

/** The visible primary buttons' labels. */
function primaries(node: FakeElement): string[] {
  return blueButtons(node).filter(shown).map((b) => b.textContent);
}

describe("Issues screen", () => {
  it("a run whose tab shows the result leaves no stale started line behind", () => {
    const s = screen();
    const frame = (run: unknown) => s.send({ type: "frame",
      frame: { project: { name: "my_app", folder: "D:\my_app" }, checkedAt: null, rechecking: null, run, tabs: [] } });
    const run = { id: "r1", tab: "issues", label: "Reading the issue", phase: "running", inTab: true };
    frame(run);
    assert.ok(s.live().textContent.includes("Reading the issue"));
    frame(null);
    assert.equal(s.live().textContent, "");
  });

  it("before the first read: the first-check skeleton", () => {
    const s = screen();
    s.show(model({ checks: { issues: null } }));
    assert.ok(s.panel().textContent.includes("Checking for the first time"));
    assert.deepEqual(rowNumbers(s.panel()), []);
  });

  it("attention: a red summary, the open issues grouped by kind, each open one holding its own fix", () => {
    const s = screen();
    s.show(model({}, [1]));
    const text = s.panel().textContent;
    assert.ok(text.includes("3 open issues need repair"));
    // Grouped by kind in the fixed order: texts, settings, unused, manual.
    assert.deepEqual(rowNumbers(s.panel()), [2, 4, 3, 1, 5, 6]);
    assert.ok(text.includes("Placeholder changed in German"), "titles are worded by the screen");
    assert.ok(text.includes("Back again"), "a reopened issue says so");
    // Issue 1 (a project file, opened): its own title, what to change, and no trip to another tab.
    assert.ok(item(s.panel(), 1).textContent.includes("A pubspec setting is missing"));
    assert.ok(item(s.panel(), 1).textContent.includes("Change the file listed."));
    assert.ok(!text.includes("Open Project Settings"));
    assert.ok(!text.includes("Pick an issue"));
    // A closed expander holds nothing but its header.
    assert.ok(!item(s.panel(), 4).textContent.includes("Fix in Problems"));
    assert.equal(s.warnings.filter((w) => /primary/.test(w)).length, 0);
  });

  it("the status segment, language, kind and search filter at once; an empty result offers Clear Filters", () => {
    const s = screen();
    s.show(model());
    const chip = (label: string) => s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith(label))[0];
    chip("Back Again").click();
    s.win.advance(1000);
    assert.deepEqual(rowNumbers(s.panel()), [2]);
    chip("Fixed").click();
    s.win.advance(1000);
    assert.deepEqual(rowNumbers(s.panel()), []);
    assert.ok(s.panel().textContent.includes("No issues match these filters."));
    buttons(s.panel(), "Clear Filters")[0].click();
    s.win.advance(1000);
    assert.equal(rowNumbers(s.panel()).length, 6);
    const search = s.panel().findAll((el) => el.tagName === "input" && el.classList.contains("is-search"))[0];
    search.value = "bye";
    search.fire("input");
    s.win.advance(1000);
    assert.deepEqual(rowNumbers(s.panel()), [6]);
  });

  it("clicking an issue opens it in place, changes no other issue, and closes it again", () => {
    const s = screen();
    s.show(model({}, [1]));
    const other = item(s.panel(), 1).textContent;
    const head = () => item(s.panel(), 4).findAll((el) => el.tagName === "summary")[0];
    head().click();
    assert.ok(item(s.panel(), 4).getAttribute("open") !== null);
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "select", args: { number: 4 } });
    s.show(model({}, [1, 4]));
    assert.ok(item(s.panel(), 4).textContent.includes("Fix in Problems"));
    assert.equal(item(s.panel(), 1).textContent, other);
    head().click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "collapse", args: { number: 4 } });
  });

  it("the Portuguese label: a picker with Brazilian first and one fix button", () => {
    const s = screen();
    s.show(model({ checks: { issues: listWith(1, { rule: "locales.pt_without_variant", fix_choices: ["br", "pt"] }) } }, [1]));
    const pick = item(s.panel(), 1).findAll((el) => el.tagName === "select")[0];
    assert.equal(pick.value, "br");
    pick.value = "pt";
    pick.fire("change");
    buttons(item(s.panel(), 1), "Apply Portuguese Name")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "applyFix", args: { number: 1, choice: "pt" } });
  });

  it("untranslated texts have a Translate button in their card", () => {
    const s = screen();
    s.show(model({}, [3]));
    buttons(item(s.panel(), 3), "Translate 1 Text")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "translate", args: { number: 3 } });
  });

  it("a project that does not allow changes: Allow Changes sits in the card in place of the fix", () => {
    const s = screen();
    const m = model({}, [3]);
    m.approval = "needed";
    m.approvalSwitch = { allowed: false, token: "tok" };
    s.show(m);
    const card = item(s.panel(), 3);
    assert.ok(card.textContent.includes("This fix changes the project's files. Press Allow Changes first."));
    assert.equal(buttons(card, "Translate 1 Text").length, 0);
    buttons(card, "Allow Changes")[0].click();
    assert.deepEqual(s.posted.filter((x) => x.type === "op").pop(), { type: "op", tab: "issues", op: "approvalAt", args: { number: 3 } });
    assert.deepEqual(s.posted.filter((x) => x.type === "confirm").pop(), { type: "confirm", tab: "issues", confirmId: "tok" });
  });

  it("a hand-made issue offers Fix in Problems and Mark Fixed, and its note can be saved", () => {
    const s = screen();
    s.show(model({}, [6]));
    buttons(s.panel(), "Fix in Problems")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "fix", args: { number: 6 } });
    buttons(s.panel(), "Mark Fixed")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "close", args: { number: 6 } });
    const area = s.panel().findAll((el) => el.tagName === "textarea" && el.getAttribute("aria-label") === "Note for this issue")[0];
    area.value = "Too stiff";
    area.fire("input");
    buttons(s.panel(), "Save Note")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "note", args: { number: 6, text: "Too stiff" } });
  });

  it("Mark Fixed's question appears inside the issue's card, in place of the button", () => {
    const s = screen();
    const r = issuesRig();
    r.ctx.memory.open = [6];
    r.ctx.memory.pending = "close";
    s.show(JSON.parse(JSON.stringify(r.state())), { id: "c1", text: "Mark issue 6 as fixed?", action: "Mark Fixed", anchor: "issue-6" });
    const slotNode = s.panel().findAll((el) => el.classList.contains("run-slot") && el.getAttribute("data-anchor") === "issue-6")[0];
    assert.ok(slotNode.textContent.includes("Mark issue 6 as fixed?"));
    // Owner rule: the card's own buttons stay while its question is open (a click replaces the question).
    assert.ok(primaries(s.panel()).includes("Mark Fixed"), "the question's action is drawn");
    assert.ok(buttons(s.panel(), "Mark Fixed").length >= 1);
    assert.ok(buttons(s.panel(), "Ignore").length >= 1, "Ignore stays beside the open question");
    assert.ok(buttons(s.panel(), "Ignore").every((b) => !b.disabled), "and is not greyed out");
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
    // The list's age is said above it (the header shows the failure), and no second "Checked" line.
    assert.ok(text.includes("Last good check"));
    assert.ok(!text.includes("Checked "), text);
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
    const words = "Last 3 checks that changed this list: 8 issues found, 3 fixed";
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

  it("fewer than two checks: no trend, and no line explaining a chart that is not there", () => {
    const s = screen();
    s.show(model({ checks: { issues: passed("issues", fixture("issues.empty.json")) } }));
    assert.ok(!s.panel().textContent.includes("trend"));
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

  it("7.11: the summary is the one worded warning and says where the fixes are", () => {
    const s = screen();
    s.show(model());
    assert.ok(s.panel().textContent.includes("The app shows these wrongly or cannot build. Next is issue #1:"));
    // No group or row repeats it with a pill of its own.
    const groups = s.panel().findAll((el) => el.classList.contains("is-groups"))[0];
    assert.equal(groups.textContent.includes("Needs attention"), false);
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
    s.win.advance(1000);
    assert.deepEqual(rowNumbers(s.panel()), [4]);
    chip("All").click();
    s.win.advance(1000);
    assert.deepEqual(rowNumbers(s.panel()), [3, 4]);
  });

  it("Ignore opens an inline reason field; Ignore Issue sends the reason, Cancel closes the field", () => {
    const s = screen();
    s.show(model({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } }, [3]));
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
    const open = model({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } }, [3]);
    s.show(open);
    buttons(s.panel(), "Ignore")[0].click();
    const field = () => s.panel().findAll((el) => el.tagName === "input" && el.getAttribute("aria-label") === "Why ignore this issue" && shown(el))[0];
    field().value = "Brand name";
    field().fire("input");
    // The tool ignored issue 3: its card now offers Stop Ignoring, not the field.
    const ignored = JSON.parse(JSON.stringify(open)) as IssuesState;
    ignored.issues.find((i) => i.number === 3)!.status = "ignored";
    Object.assign(ignored.details[0], { status: "ignored", canIgnore: false, canUnignore: true, next: { kind: "ignored" } });
    s.show(ignored);
    assert.equal(field(), undefined);
    // Stop Ignoring went through: back to the plain Ignore button, the old reason gone.
    s.show(open);
    assert.equal(field(), undefined);
    buttons(s.panel(), "Ignore")[0].click();
    assert.equal(field().value, "");
  });

  it("an old ignored issue opened elsewhere does not move under Open; its result above the list reads right", () => {
    const s = screen();
    const state = model({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } }, [4]);
    s.show(state);
    assert.deepEqual(rowNumbers(s.panel()), [3], "expanded while ignored: it stays in its own segment");
    s.show({ ...state, notes: { sync: null, detail: { code: "unignored", number: 4 } } });
    const text = s.panel().textContent;
    assert.ok(text.includes("Issue 4 counts as open again."));
    assert.ok(!text.includes("The change did not go through."));
  });

  it("an unsaved settings change offers the way to Save to Project beside its line", () => {
    const s = screen();
    s.show({ ...model({}, [1]), notes: { sync: null, detail: { code: "unsaved", number: 1 } } });
    assert.ok(item(s.panel(), 1).textContent.includes("press Save to Project"));
    // W9: the Save to Project bar is on Setup > Languages (another screen), opened through the openScreen command.
    buttons(item(s.panel(), 1), "Open Languages")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: "languages" });
  });

  it("Fix All shows for two or more fixes, sends the picked variant and lists each result", () => {
    const s = screen();
    const base = model();
    const offer = { count: 2, picks: [{ number: 1, title: "Portuguese has no variant", choices: ["br", "pt"] }] };
    s.show({ ...base, approval: "ok_or_unknown", fixAll: { count: 1, picks: [] } });
    assert.equal(buttons(s.panel(), "Fix 1 Issue Automatically").length, 0, "one fix keeps its own card button");
    s.show({ ...base, approval: "ok_or_unknown", fixAll: offer });
    const select = s.panel().findAll((el) => el.tagName === "select" && el.parentNode!.textContent.includes("issue #1"))[0];
    assert.equal(select.value, "br", "the default variant is selected");
    buttons(s.panel(), "Fix 2 Issues Automatically")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "fixAll", args: { choices: { 1: "br" } } });
    s.show({ ...base, approval: "ok_or_unknown", fixAll: offer, allResult: [
      { number: 1, title: "First", status: "unsaved", reason: "Added to the copy.", changes: [], settings_files: [] },
      { number: 2, title: "Second", status: "failed", reason: "Held open.", changes: [], settings_files: [] }] });
    const text = s.panel().textContent;
    assert.ok(text.includes("Not saved to the project") && text.includes("Held open.") && text.includes("Press the Fix Automatically button again"));
    buttons(s.panel(), "Open Languages")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "command", command: "saropaTranslate.openScreen", args: "languages" });
  });

  it("a result that arrives on a collapsed card is shown under its header", () => {
    const s = screen();
    s.show({ ...model(), notes: { sync: null, detail: { code: "noted", number: 1 } } });
    const card = item(s.panel(), 1);
    assert.equal(card.getAttribute("open"), null);
    const after = card.parentNode!.findAll((el) => el.classList.contains("is-after"))[0];
    assert.ok(after.textContent.length > 0 && shown(after));
  });

  it("an ignored issue's card: its reason and Stop Ignoring, no fix pushed", () => {
    const s = screen();
    const r = issuesRig({ checks: { issues: passed("issues", fixture("issues.ignored.json")) } });
    r.ctx.memory.open = [4];
    s.show(JSON.parse(JSON.stringify(r.state())));
    // The Ignored segment is where the ignored issue is listed.
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Ignored"))[0].click();
    const text = s.panel().textContent;
    assert.ok(text.includes("Placeholder renamed on purpose for German grammar"));
    assert.ok(text.includes("Ignored on purpose."));
    assert.equal(buttons(s.panel(), "Ignore").length, 0);
    assert.equal(buttons(s.panel(), "Fix in Problems").length, 0, "no fix pushed for an accepted issue");
    buttons(s.panel(), "Stop Ignoring")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "unignore", args: { number: 4 } });
  });

  it("nothing open but fixed issues exist: said plainly, with Show All Issues instead of a Clear Filters that does nothing", () => {
    const s = screen();
    const doc = fixture("issues.ok.json") as { issues: object[]; summary: object };
    const closed = { ...doc, summary: { ...doc.summary, open: 0, reopened: 0, broken: 0, warning: 0, closed: 6 },
      issues: doc.issues.map((i) => ({ ...i, status: "closed", closed_at: AT, close_reason: "check_passed", closed_by: "tool" })) };
    s.show(model({ checks: { issues: passed("issues", closed) } }));
    assert.ok(s.panel().textContent.includes("Fixed and ignored issues are not shown here."));
    assert.ok(!s.panel().textContent.includes("No issues match these filters."));
    assert.ok(s.panel().textContent.includes("One issue is one kind of problem in one language."));
    buttons(s.panel(), "Show All Issues")[0].click();
    s.win.advance(1000);
    // The groups of the rows that now show start closed, as always.
    s.panel().findAll((el) => el.classList.contains("kit-group-toggle") && el.getAttribute("aria-expanded") !== "true")
      .forEach((el) => el.click());
    s.win.advance(1000);
    assert.equal(rowNumbers(s.panel()).length, 6);
  });

  it("the Undo line redraws on its own, one result line stands, and a refused Undo gets Allow Changes", () => {
    const s = screen();
    const base = model({}, [6]);
    const note = { sync: null, detail: { code: "fixed" as const, number: 6 } };
    const line = { text: "Changed 1 lines in 1 files.", tone: "neutral" as const, token: "u" };
    s.show({ ...base, notes: note, undo: { number: 6, line } });
    assert.ok(!item(s.panel(), 6).textContent.includes("Change made."));
    s.show({ ...base, notes: note, undo: { number: 6, line: { ...line, busy: true as const } } });
    assert.ok(item(s.panel(), 6).textContent.includes("Undoing"));
    s.show({ ...base, approval: "needed", approvalSwitch: { allowed: false, token: "tok" },
      undo: { number: 6, line: { ...line, text: "Allow changes to this project first, then press Undo again.", tone: "bad" as const } } });
    assert.equal(buttons(item(s.panel(), 6), "Allow Changes").length, 1);
    // UX redesign 5.2: the refused Undo's fix is a gray button, the tab keeps one blue button.
    assert.deepEqual(blues(item(s.panel(), 6)), []);
  });

  it("a failed change draws Open Log when there is one, and names no log otherwise", () => {
    const s = screen();
    const base = model({}, [6]);
    s.show({ ...base, notes: { sync: null, detail: { code: "failed", number: 6, text: "It stopped.", logRef: "L1" } } });
    buttons(item(s.panel(), 6), "Open Log")[0].click();
    assert.equal((s.posted.filter((x) => x.type === "openRef").pop() as { ref: string }).ref, "L1");
    s.show({ ...base, notes: { sync: null, detail: { code: "failed", number: 6, text: "It stopped." } } });
    assert.equal(buttons(item(s.panel(), 6), "Open Log").length, 0);
    assert.ok(!item(s.panel(), 6).textContent.includes("The log says why"));
  });

  it("the note draft stays until the saved note matches what was sent, so a note can be cleared", () => {
    const s = screen();
    const noted = model({ checks: { issues: listWith(6, { note: "Old" }) } }, [6]);
    s.show(noted);
    const area = () => item(s.panel(), 6).findAll((el) => el.tagName === "textarea")[0];
    area().value = "";
    area().fire("input");
    buttons(item(s.panel(), 6), "Save Note")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "note", args: { number: 6, text: "" } });
    // The save failed: the box still shows what was typed, not the old note.
    s.show({ ...noted, notes: { sync: null, detail: { code: "failed", number: 6, text: "It stopped." } } });
    assert.equal(area().value, "");
    s.show(model({}, [6]));
    assert.equal(area().value, "");
    s.show(noted);
    assert.equal(area().value, "Old", "the draft went once the saved note matched");
  });

  it("a card without a Translate button never speaks of one; held texts are shown in Problems, languages on Setup", () => {
    const s = screen();
    const blocked = model({}, [3]);
    blocked.approval = "needed";
    s.show(blocked);
    assert.ok(!item(s.panel(), 3).textContent.includes("The button opens Translate"));
    const off = model({}, [3]);
    off.translation = false;
    off.details[0].samples[0].ref = "r9";
    s.show(off);
    buttons(item(s.panel(), 3), "Open Language File")[0].click();
    assert.equal((s.posted.filter((x) => x.type === "openRef").pop() as { ref: string }).ref, "r9");
    const held = model({ checks: { issues: listWith(3, { translatable: 0 }) } }, [3]);
    s.show(held);
    assert.equal(buttons(item(s.panel(), 3), "Show in Problems").length, 1);
    buttons(item(s.panel(), 3), "Open Languages")[0].click();
    assert.deepEqual(s.posted.filter((x) => x.type === "command").pop(),
      { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "languages" }] });
  });

  it("a failed read with a sync error offers Update Issue List once; mixed reports are updated, not closed", () => {
    const s = screen(true);
    const failed: CheckResult = { kind: "issues", at: "2026-12-01T10:00:00.000Z", ok: false, data: null,
      lastGood: { at: AT, data: fixture("issues.ok.json") }, error: { line: "The issue database cannot be read.", log: "L.log" } };
    const m = model({ dev: true, checks: { issues: failed, project: passed("project", fixture("project-check.issues-error.json")) } });
    m.qa!.rows[0].tool = "resolved";
    m.qa!.rows[0].qa = "open";
    m.qa!.rows[1] = { ...m.qa!.rows[0] };
    m.qa!.rows[1].tool = "detected";
    m.qa!.rows[1].qa = "closed";
    m.qa!.closable = 1;
    s.show(m);
    assert.equal(buttons(s.panel(), "Update Issue List").length, 1);
    assert.equal(buttons(s.panel(), "Update 2 Reports").length, 1);
  });

  /** The blue buttons (with or without the tab's marker) shown under node. */
  function blues(node: FakeElement): string[] {
    return node.findAll((el) => el.tagName === "button" && el.classList.contains("btn") && !el.classList.contains("btn-secondary")
      && !el.classList.contains("btn-link") && shown(el)).map((b) => b.textContent);
  }

  it("5.3: every group starts closed with its name, count, how many need work and one gray button", () => {
    const s = screen();
    s.show(model(), null, true);
    assert.deepEqual(rowNumbers(s.panel()), [], "nothing opens by itself, whatever is broken");
    const groups = s.panel().findAll((el) => el.classList.contains("kit-group"));
    assert.equal(groups.length, 4);
    assert.ok(groups[0].textContent.includes("Translated texts") && groups[0].textContent.includes("need work"));
    const fix = groups[0].findAll((el) => el.tagName === "button" && el.textContent === "Open Issue #2")[0];
    assert.ok(fix.classList.contains("btn-secondary"), "the tab's blue button is the top block's");
    fix.click();
    assert.ok(rowNumbers(s.panel()).includes(2));
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "select", args: { number: 2 } });
  });

  it("5.7: the top block offers the first open issue's fix as the one primary, whatever the filter", () => {
    const s = screen();
    s.show(model());
    // Issue 1 is a settings issue without a fix of the tool's own or a file to open: the block opens it.
    assert.deepEqual(primaries(s.panel()), ["Show Issue #1"]);
    buttons(s.panel(), "Show Issue #1")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "issues", op: "lead", args: { number: 1 } });
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Fixed"))[0].click();
    assert.deepEqual(primaries(s.panel()), ["Show Issue #1"], "a filter never changes the block");
  });

  it("5.7: an open question's action replaces the top block's button, and its group opens", () => {
    const s = screen();
    s.show(model({}, [6]), { id: "c1", text: "Mark issue 6 as fixed?", action: "Mark Fixed", anchor: "issue-6" }, true);
    // The top block's button stays beside the question's (owner rule: nothing is hidden because a prompt is open).
    assert.ok(primaries(s.panel()).includes("Mark Fixed"));
    assert.ok(primaries(s.panel()).length >= 2, "the top block's own button stays: " + primaries(s.panel()).join(", "));
    assert.ok(rowNumbers(s.panel()).includes(6), "the group of the question opens, so it is seen");
  });

  it("one blue button per issue card, also while changes are not allowed or a settings change is unsaved", () => {
    for (const number of [1, 2, 3, 4, 5, 6]) {
      const s = screen();
      s.show(model({}, [number]));
      const found = blues(item(s.panel(), number));
      assert.ok(found.length <= 1, "issue " + number + ": " + found.join(", "));
    }
    const s = screen();
    const needed = model({ checks: { issues: listWith(1, { fix_choices: ["apply"] }) } }, [1]);
    needed.approval = "needed";
    needed.approvalSwitch = { allowed: false, token: "tok" };
    Object.assign(needed.details[0].next, { ref: "r1" });
    s.show(needed);
    // UX redesign 5.2: the top block holds the tab's one blue button; the card's own Allow Changes is gray.
    assert.deepEqual(blues(item(s.panel(), 1)), []);
    assert.deepEqual(primaries(s.panel()), ["Allow Changes"], "the blocked fix of the first issue asks in the top block");
    s.show({ ...model({}, [1]), notes: { sync: null, detail: { code: "unsaved", number: 1 } } });
    // The unsaved change keeps its button (Open Languages), gray: one blue button per tab (UX redesign 5.2).
    assert.deepEqual(blues(item(s.panel(), 1)), []);
    assert.equal(buttons(item(s.panel(), 1), "Open Languages").length, 1);
  });
});
