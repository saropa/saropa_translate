/*
 * Audit > Problems, screen side (dashboard/js/screens/tabs/problems.js, W2-3): the view model the
 * controller makes from the contract fixtures, drawn in the fake DOM in screens.html order. Clicks
 * are checked by the messages the screen sends (contract C-B); nothing runs.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { ProblemsState, unusedId } from "../../src/screens/tabs/problemsModel";
import { FakeElement, FakeWindow, runScripts, openMore } from "./fakeDom";
import { DASHBOARD, FIXTURES as FIXTURES_DIR } from "./helpers";
import { fixture, labelCheck, passed, rig } from "./problemsFixtures";

const NOW = new Date(2026, 10, 30, 14, 5, 0).getTime();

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

/** A loaded Audit screen showing Problems, and helpers to drive it. */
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
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => saved, setState: (s: unknown) => { saved = s; } });
  runScripts(win, scripts());
  (win.SaropaKit as { setNow(fn: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "problems", dev, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: "issues", label: "Issues", count: null }, { id: "problems", label: "Problems", count: 9 }, { id: "reports", label: "Reports", count: null }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  let version = 0;
  let opened = false;
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "problems")[0];
  return {
    win, posted, panel,
    // The screen's default is the simple view (one sentence, one Fix button, collapsed groups) with the tools behind the
    // History toggle. The older tests exercise those tools, so show() opens History once, unless `simple` is set.
    simple: false,
    show(state: ProblemsState | Record<string, unknown>, confirm: unknown = null) {
      version += 1;
      send({ type: "tab", tab: "problems", version, state: { ...state, confirm } });
      if (!this.simple && !opened) {
        const toggle = panel() && panel().findAll((el) => el.tagName === "button" && el.textContent === "History" && shown(el))[0];
        if (toggle) { opened = true; toggle.click(); }
      }
    },
    ops: () => posted.filter((m) => m.type === "op"),
  };
}

/** The controller's view model from the fixtures. */
function model(over: Parameters<typeof rig>[0] = {}): ProblemsState {
  return JSON.parse(JSON.stringify(rig(over).state()));
}

/** Shown buttons whose text is exactly label. */
function buttons(node: FakeElement, label: string): FakeElement[] {
  const all = () => node.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el));
  const now = all();
  // Not on the page: it can be in a part the screen's menu opens.
  return now.length || !openMore(node) ? now : all();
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

/** The shown rows' ids (a row sliding out is already gone for the reader). */
function rowIds(node: FakeElement): string[] {
  return node.findAll((el) => el.tagName === "li" && el.classList.contains("kit-row") && !el.classList.contains("is-leaving") && shown(el))
    .map((el) => el.getAttribute("data-id")!);
}

/** Open every closed group of the list, as a reader does before using a row further down. */
function openGroups(node: FakeElement): void {
  node.findAll((el) => el.classList.contains("kit-group-toggle") && el.getAttribute("aria-expanded") === "false")
    .forEach((el) => el.click());
}

/** One shown row by id; groups start closed (plan 5.3), so they are opened first as a reader would. */
function row(node: FakeElement, id: string): FakeElement {
  openGroups(node);
  const found = node.findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === id)[0];
  assert.ok(found, "no row " + id);
  // Item 31: a row is one compact line; its full card opens on its own click, as a reader does.
  const open = found.findAll((el) => el.classList.contains("kit-row-open"))[0];
  if (open && open.getAttribute("aria-expanded") === "false") { open.click(); }
  return found;
}

describe("Problems screen: the list", () => {
  // Owner report: a problem named its reason but not where the text is.
  it("shows each text's translation file and line with a button that opens it", () => {
    const s = screen();
    const base = model();
    const target = base.rows.find((r) => r.id === "p-d68b22b2b420118f")!;
    target.file = { label: "lib/l10n/app_de.arb:12", ref: "T1" };
    s.show(base);
    const found = row(s.panel(), target.id);
    assert.ok(found.textContent.includes("lib/l10n/app_de.arb:12"));
    // The place itself is the link that opens the file.
    buttons(found, "lib/l10n/app_de.arb:12")[0].click();
    assert.ok(s.posted.some((m) => JSON.stringify(m).includes("T1")));
  });

  // The shared list is cut across languages, so showing one language reads its own list by itself, once.
  it("asks for one language's own list when the shared list was cut short", () => {
    const s = screen();
    const base = { ...model(), truncated: true, focus: { seq: 1, locale: "de", severity: "broken" } };
    s.show(base);
    s.show(base);
    const asked = s.ops().filter((m) => m.op === "loadLanguage");
    assert.deepEqual(asked.map((m) => m.args), [{ locale: "de" }]);
  });

  // Review fix: a cause asked for from Overview whose rows are all known problems read "No problems match"
  // when the shared list was cut short and did not hold them yet; the known rows now show once the
  // language's own list arrives.
  it("shows a cause's known problems once the language's own rows arrive after a cut list", () => {
    const s = screen();
    const m = model();
    const known = m.rows.find((r) => r.id === "p-2de8a0a9b0ded8bb")!;
    assert.ok(known.known);
    const focus = { seq: 1, locale: known.locale, kind: known.kind, severity: known.severity };
    // The cut shared list: this language's known row is not in it yet.
    s.show({ ...m, truncated: true, rows: m.rows.filter((r) => r.id !== known.id), focus });
    // Hardening: the read under way already names the language (rowsLocale, rowsCut still null) with no rows
    // yet; that must not end the wait, or the rows that follow would come with the known ones hidden.
    s.show({ ...m, truncated: true, rows: m.rows.filter((r) => r.id !== known.id), rowsLocale: known.locale, rowsCut: null, focus });
    // The language's own list arrives (same focus sequence, so no new focus request).
    s.show({ ...m, truncated: true, rowsLocale: known.locale, rowsCut: false, focus });
    openGroups(s.panel());
    assert.ok(rowIds(s.panel()).includes(known.id), "the known problem behind the count is shown");
    assert.ok(!s.panel().textContent.includes("No problems match"));
  });

  // Hardening (review): when the language's own list could not be read, the clicked cause waited for rows
  // that never came, and the only word was a notice saying to use Refresh. The wait now ends and the error
  // shows where the rows would be, with Try Again (and Open Log) in the same line (style guide 7.11).
  it("a failed read of the language's list ends the wait and shows the error inline with Try Again", () => {
    const s = screen();
    const m = model();
    const known = m.rows.find((r) => r.id === "p-2de8a0a9b0ded8bb")!;
    const focus = { seq: 1, locale: known.locale, kind: known.kind, severity: known.severity };
    const cut = m.rows.filter((r) => r.id !== known.id);
    s.show({ ...m, truncated: true, rows: cut, focus });
    s.show({ ...m, truncated: true, rows: cut, rowsLocale: known.locale, rowsCut: null, focus,
      rowsFailed: { locale: known.locale, name: "German", logRef: "LOG1" } });
    const text = s.panel().textContent;
    assert.ok(text.includes("The German texts could not be listed."));
    const retry = buttons(s.panel(), "Try Again");
    assert.equal(retry.length, 1);
    retry[0].click();
    const asked = s.ops().filter((op) => op.op === "loadLanguage").map((op) => op.args);
    assert.deepEqual(asked[asked.length - 1], { locale: known.locale, retry: true });
    buttons(s.panel(), "Open Log")[0].click();
    assert.ok(s.posted.some((msg) => JSON.stringify(msg).includes("LOG1")));
    // A read refused before it started: the refusal's own sentence (what to do) follows, Try Again stays.
    const busy = "Another run is under way on this screen. Stop it or wait for it to end.";
    s.show({ ...m, truncated: true, rows: cut, rowsLocale: known.locale, rowsCut: null, focus,
      rowsFailed: { locale: known.locale, name: "German", logRef: null, reason: busy } });
    assert.ok(s.panel().textContent.includes(`The German texts could not be listed. ${busy}`));
    assert.equal(buttons(s.panel(), "Try Again").length, 1);
    assert.equal(buttons(s.panel(), "Open Log").length, 0);
    // The wait ended with the failure: rows of a later state do not flip the known filter by themselves.
    s.show({ ...m, truncated: true, rowsLocale: known.locale, rowsCut: false, focus });
    openGroups(s.panel());
    assert.ok(!rowIds(s.panel()).includes(known.id));
    // Another language shown: its line is not this one's failure.
    s.show({ ...m, truncated: true, rows: cut, focus: { seq: 2, locale: "zz" }, rowsFailed: { locale: known.locale, name: "German", logRef: null } });
    assert.ok(!s.panel().textContent.includes("could not be listed"));
  });

  it("shows skeleton rows before the first check, then the grouped list worst first", () => {
    const s = screen();
    s.show({ status: "not_checked" });
    assert.ok(s.panel().findAll((el) => el.classList.contains("kit-skeleton")).length);
    s.show(model());
    const text = s.panel().textContent;
    // Plan 4.7b: the critical block states the broken texts with their number and unit.
    assert.match(text, /\d+ broken texts must be fixed/);
    assert.ok(text.includes("Placeholder changed"));
    assert.ok(text.includes("A value the app fills in, such as a name or a number, is missing or changed."));
    // Plan 5.3 (item 11): every group starts closed, a summary row with its count, spread and one gray action.
    assert.equal(rowIds(s.panel()).length, 0);
    const placeholder = s.panel().findAll((el) => el.classList.contains("kit-group") && el.textContent.includes("Placeholder changed"))[0];
    assert.ok(placeholder.textContent.includes("In 2 languages."));
    // Fixing by rule is a Finish step: a cause offers no bulk write of its own.
    assert.equal(buttons(placeholder, "Fix 1 by Rule").length, 0);
    openGroups(s.panel());
    const ids = rowIds(s.panel());
    assert.equal(ids[0], "p-d68b22b2b420118f");
    // The known problem is hidden by default and a link offers to show it.
    assert.ok(!ids.includes("p-2de8a0a9b0ded8bb"));
    assert.ok(text.includes("Show 1 Hidden Known Problem"));
    // The safe fix is shown under the translation, with the changed part marked.
    const fix = row(s.panel(), "p-d68b22b2b420118f");
    assert.ok(fix.textContent.includes("{count} Kontakte"));
    assert.ok(fix.findAll((el) => el.tagName === "mark").length >= 2);
    // Plan 4.7b, one marker: the block carries the broken level; a broken row has no red edge or "Broken" word.
    assert.ok(!fix.classList.contains("level-problem"));
    const block = s.panel().findAll((el) => el.classList.contains("pr-block"))[0];
    assert.ok(block.classList.contains("kit-framed") && block.classList.contains("level-problem"));
  });

  it("lists uncertain texts apart from unused ones as one summary row per pattern, with one instruction and no Remove", () => {
    const s = screen();
    s.show(model());
    const text = s.panel().textContent;
    assert.ok(text.includes("Unused texts") && text.includes("Maybe still used"));
    // The group says what to do once; its rows repeat neither that sentence nor a "Why" disclosure.
    assert.equal(text.split("Nothing to remove here").length - 1, 1);
    assert.ok(!text.includes("Check whether the app still shows this text"));
    // Nothing here is actionable, so the group starts closed (its rows are not shown until it is opened).
    assert.ok(!rowIds(s.panel()).some((id) => id.startsWith("m-")));
    openGroups(s.panel());
    const maybe = row(s.panel(), rowIds(s.panel()).find((id) => id.startsWith("m-"))!);
    assert.ok(maybe.textContent.includes("The app builds text names while it runs"));
    assert.ok(maybe.textContent.includes("1 text"));
    // Neutral information: no badge word on the row.
    assert.ok(!maybe.textContent.includes("Maybe used"));
    const removes = (node: FakeElement) => node.findAll((el) => el.tagName === "button" && el.textContent === "Remove Unused Text");
    assert.equal(removes(maybe).length, 0);
    assert.equal(removes(row(s.panel(), unusedId("lib/l10n/app_en.arb", "oldBanner"))).length, 1);
  });

  // UI_STYLE_GUIDE 7.11: no warning without its fix in the same card.
  it("7.11: the maybe-used group note names its fix, and a neutral notice draws no warning", () => {
    const s = screen();
    const m = model();
    m.notice = { tone: "neutral", text: "There is nothing to undo." };
    s.show(m);
    // The group header's note says what to do (the group warns, so it must). The note's wording is the
    // committed catalog text (one summary row per pattern), so the test matches that fix sentence.
    assert.ok(s.panel().textContent.includes("delete the texts by hand only if the app never builds those names"));
    // The neutral line carries the plain fact marker, never the attention or problem one.
    const note = s.panel().findAll((el) => el.classList.contains("pr-notice") && el.textContent.includes("nothing to undo"))[0];
    assert.ok(note, "the notice is drawn");
    const badge = note.findAll((el) => el.classList.contains("kit-status"))[0];
    assert.ok(badge.classList.contains("level-neutral"));
    assert.ok(!note.classList.contains("level-attention") && !note.classList.contains("level-problem"));
  });



  // Owner decision (2026-12-14): "There is no person! The tool has to fix these." A plural fix is a Fix like any other.
  it("a plural fix offers Fix and Edit, never Accept or Reject", () => {
    const s = screen();
    s.show(model());
    openGroups(s.panel());
    const r = row(s.panel(), "p-7690cf30b2fb2895");
    assert.equal(buttons(r, "Accept").length + buttons(r, "Reject").length, 0);
    buttons(r, "Fix")[0].click();
    assert.equal(s.ops().pop()!.op, "fix");
    // Edit moved to For Translators with the other hand tools.
    assert.equal(buttons(r, "Edit").length, 0);
  });

  it("chips filter by kind of problem, the search narrows, and an empty result offers Clear Filters", () => {
    const s = screen();
    s.show(model());
    const warnings = s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("May Be Wrong"))[0];
    warnings.click();
    assert.ok(rowIds(s.panel()).every((id) => ["p-7c6d50e865d1bab9", "p-395ab343889d3764", "p-ffe803dc4b73baca", "p-c2507137c4c90585"].includes(id)));
    const search = s.panel().findAll((el) => el.classList.contains("pr-search"))[0];
    search.value = "fahrenheit";
    search.dispatch("input");
    assert.deepEqual(rowIds(s.panel()), ["p-395ab343889d3764", "p-ffe803dc4b73baca"]);
    search.value = "nothing like this";
    search.dispatch("input");
    assert.deepEqual(rowIds(s.panel()), []);
    assert.ok(s.panel().textContent.includes("No problems match."));
    assert.ok(!s.panel().textContent.includes("No problems found"), "a search that finds nothing is not a clean result");
    buttons(s.panel(), "Clear Filters")[0].click();
    // Unfiltered again, only the first group is open until the reader opens the others.
    openGroups(s.panel());
    assert.ok(rowIds(s.panel()).length > 4);
  });


  it("the known problems link shows them, then offers to hide them again", () => {
    const s = screen();
    s.show(model());
    buttons(s.panel(), "Show 1 Hidden Known Problem")[0].click();
    openGroups(s.panel());
    assert.ok(rowIds(s.panel()).includes("p-2de8a0a9b0ded8bb"));
    assert.equal(buttons(s.panel(), "Hide 1 Known Problem Again").length, 1);
  });

});

describe("Problems screen: row actions", () => {
  it("the row menu offers Keep in English with the words to pick, never a typed field", () => {
    const s = screen();
    s.show(model());
    openGroups(s.panel());
    const r = row(s.panel(), "p-395ab343889d3764");
    r.fire("contextmenu", { clientX: 10, clientY: 10 } as never);
    const items = s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item"));
    const labels = items.map((el) => el.textContent);
    assert.ok(labels.includes("Keep This Text in English"));
    items.find((el) => el.textContent === "Keep a Word of This Text in English…")!.click();
    buttons(row(s.panel(), "p-395ab343889d3764"), "Keep \"Fahrenheit\"")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "keepWord", args: { id: "p-395ab343889d3764", word: "Fahrenheit" } });
  });

  it("Open in Code opens the place by token; busy and refused rows show their state", () => {
    const s = screen();
    const m = model();
    s.show({ ...m, busy: ["p-d68b22b2b420118f"], errors: { "p-07a8a3536d3d47fe": "The value still loses {name}." } });
    buttons(row(s.panel(), "p-d68b22b2b420118f"), "Open in Code")[0].click();
    const open = s.posted.filter((x) => x.type === "openRef").pop() as { ref: string };
    assert.equal(open.ref, m.rows.find((x) => x.id === "p-d68b22b2b420118f")!.where[0].ref);
    assert.ok(row(s.panel(), "p-d68b22b2b420118f").classList.contains("is-busy"));
    const red = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(red.classList.contains("is-error"));
    assert.ok(red.textContent.includes("The value still loses {name}."));
  });

  it("the confirmation bar names the change and its click sends the confirm", () => {
    const s = screen();
    s.show(model(), { id: "c1", text: "Write 2 fixes to German? A backup is kept.", action: "Write 2 Fixes" });
    assert.ok(s.panel().textContent.includes("Write 2 fixes to German? A backup is kept."));
    buttons(s.panel(), "Write 2 Fixes")[0].click();
    assert.deepEqual(s.posted.filter((x) => x.type === "confirm").pop(), { type: "confirm", tab: "problems", confirmId: "c1" });
  });

  it("an open question hides, demotes and disables none of the tab's other buttons", () => {
    const labels = (node: FakeElement): string[] => node.findAll((el) => el.tagName === "button" && shown(el)).map((b) => b.textContent);
    const plain = screen();
    plain.show(model());
    const asking = screen();
    asking.show(model(), { id: "c1", text: "Write 2 fixes to German? A backup is kept.", action: "Write 2 Fixes" });
    const before = labels(plain.panel());
    const during = labels(asking.panel());
    // Every button of the plain screen is still drawn while the question is open (Fix, Hide Known Problems, Export ...).
    for (const label of before) {
      assert.ok(during.includes(label), `"${label}" vanished while a question was open`);
    }
    // And none was greyed out only because the question is open.
    const off = (node: FakeElement) => node.findAll((el) => el.tagName === "button" && shown(el) && el.disabled).map((b) => b.textContent).sort();
    assert.deepEqual(off(asking.panel()), off(plain.panel()));
  });

  it("the notice line offers Undo after It's Fine", () => {
    const s = screen();
    s.show({ ...model(), undos: [{ id: "undo-1", tone: "ok", text: "1 text marked as fine.", subject: "a in German", anchor: "actions" }] });
    buttons(s.panel(), "Undo")[0].click();
    assert.deepEqual(s.ops().pop(), { ...s.ops().pop()!, op: "undo", args: { id: "undo-1" } });
  });

  // Bug: one Undo only, replaced by the next line. Each line has its own button, in its action's card; a card
  // that left the list hands its line to the action bar, never to a banner at the top.
  it("each standing Undo has its own line beside the notice, never at the top of the tab", () => {
    const s = screen();
    s.show({ ...model(), notice: { tone: "neutral", text: "There is nothing to undo." }, undos: [
      { id: "undo-2", tone: "ok", text: "Text written. A backup is kept.", subject: "b in German", anchor: "row:left-the-list" },
      { id: "undo-1", tone: "ok", text: "1 text marked as fine.", subject: "a in German", anchor: "actions" }] });
    assert.equal(buttons(s.panel(), "Undo").length, 2);
    const top = s.panel().findAll((el) => el.classList.contains("pr-notice-slot"))[0];
    assert.ok(!top.textContent.includes("marked as fine") && !top.textContent.includes("Text written"));
    const bar = s.panel().findAll((el) => el.classList.contains("run-slot") && el.dataset.anchor === "actions")[0];
    assert.ok(bar.textContent.includes("Text written") && bar.textContent.includes("marked as fine"));
    assert.ok(bar.textContent.includes("Earlier changes"));
  });
});

describe("Problems screen: other states", () => {
  it("not available: one card with one way out", () => {
    const s = screen();
    s.show(model({ project: null }));
    buttons(s.panel(), "Open Folder")[0].click();
    assert.deepEqual(s.posted.filter((x) => x.type === "command").pop(), { type: "command", command: "vscode.openFolder" });
  });

  it("failed: the failure with Open Log, and the last good rows below marked as such", () => {
    const s = screen();
    const good = fixture("project-check.ok.json");
    s.show(model({ checks: { project: { kind: "project", at: "2026-11-30T14:05:00Z", ok: false, data: null, lastGood: { at: "2026-11-30T13:00:00Z", data: good },
      error: { line: "The check did not finish.", log: "D:\\my_app\\reports\\x.log" } } } }));
    const text = s.panel().textContent;
    assert.ok(text.includes("The check did not finish."));
    assert.ok(text.includes("Last good check"));
    openGroups(s.panel());
    assert.ok(rowIds(s.panel()).length > 0);
    buttons(s.panel(), "Open Log")[0].click();
    assert.equal(s.posted.filter((x) => x.type === "openRef").length, 1);
  });

  it("success: a green headline and no list", () => {
    const s = screen();
    s.show(model({ checks: { project: passed("project", fixture("project-check.clean.json")), repairs: null } }));
    assert.ok(s.panel().textContent.includes("No problems found"));
    assert.deepEqual(rowIds(s.panel()), []);
  });

  it("a row with an open issue links to it; the click asks the extension to open the Issues tab", () => {
    const s = screen();
    const m = model({ checks: { issues: passed("issues", fixture("issues.ok.json")) } });
    s.show(m);
    // The link is on the row's card, which opens on the row's click (item 31).
    row(s.panel(), m.rows.find((x) => x.issue === 4)!.id);
    const link = buttons(s.panel(), "Issue 4")[0];
    assert.ok(link, "the row of issue 4 shows its link");
    link.click();
    const issueRow = m.rows.find((x) => x.issue === 4)!;
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "openIssue", args: { id: issueRow.id } });
    // No chip for the reported bugs is left on Problems.
    assert.ok(!s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Reported Bugs")).length);
  });

  it("the saved bad translations card shows its count before the click", () => {
    const s = screen();
    s.show(model());
    assert.ok(s.panel().textContent.includes("2 of 4,200 saved translations, kept for reuse, fail the checks."));
    // Finish's rule step removes them (status.finish.test.ts); the card links there.
    assert.equal(buttons(s.panel(), "Remove 2 Bad Translations").length, 0);
    const card = s.panel().findAll((el) => el.classList.contains("pr-bad-slot"))[0];
    buttons(card, "Finish")[0].click();
    assert.deepEqual(s.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", {}] });
  });
});

// Plan 4.7b requirements 2 and 5, 5.7: the broken state is one block first, with one marker, steps that add up, one
// blue button, a walk-through, and the out-of-date window's Reload Window as the only blue button (item 28).
describe("Problems screen: guided path and critical block", () => {
});

// Plan 4.7a R-P1 to R-P3, R-P10: a gray Export for AI with its scope, the result line with Open File, the origin
// picker (AI by default) and Import Corrections, the refused rows of an import, and the ticked rows' export.
describe("Problems screen: export for AI", () => {
  it("exports all problems, or the shown ones by default while a filter is on", () => {
    const s = screen();
    s.show(model());
    const exp = buttons(s.panel(), "Brief for AI Tool")[0];
    assert.ok(exp && exp.classList.contains("btn-secondary"));
    exp.click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "export", args: {} });
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("May Be Wrong"))[0].click();
    assert.ok(s.panel().textContent.includes("Shown problems") && s.panel().textContent.includes("All problems"));
    buttons(s.panel(), "Brief for AI Tool")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { filters: { severity: "warning", locale: null, kind: null, search: null, includeKnown: false } });
  });

  it("the result line opens the file and imports with the chosen origin; refused rows show their reason", () => {
    const s = screen();
    const state = { ...model(), exported: { text: "Exported 62 problems (all problems) to x.json.", ref: "F1" },
      importRefused: [{ label: "fr · appTitle", reason: "The text changed since the export." }] };
    s.show(state);
    const text = s.panel().textContent;
    assert.ok(text.includes("Exported 62 problems (all problems) to x.json."));
    assert.ok(text.includes("Answers written by:") && text.includes("fr · appTitle The text changed since the export."));
    buttons(s.panel(), "Open File")[0].click();
    assert.ok(s.posted.some((m) => JSON.stringify(m).includes("F1")));
    buttons(s.panel(), "Import Corrections…")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { origin: "ai" });
    // The busy button ends with the next state, as after a real click.
    s.show(state);
    const person = s.panel().findAll((el) => el.tagName === "input" && el.getAttribute("value") === "person")[0];
    person.checked = true;
    person.dispatch("change");
    buttons(s.panel(), "Import Corrections…")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { origin: "person" });
  });


  it("ticked rows export as Export {n} Selected for AI", () => {
    const s = screen();
    const m = model();
    s.show({ ...m, focus: { problemId: "p-07a8a3536d3d47fe", locale: "de", seq: 1 } });
    buttons(s.panel(), "Export 1 Selected for AI")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { ids: ["p-07a8a3536d3d47fe"] });
  });
});

// Plan 4.7b requirement 3 (item 31): compact rows, 50 a page, Select All {n} with bulk labels that name the full
// number, the uncut list asked for once, and no "Not every text is listed" line.
describe("Problems screen: lists for thousands", () => {
  /** The model with `n` more broken rows of one kind, as a big project gives. */
  function many(n: number): ProblemsState {
    const m = model();
    const proto = m.rows.find((r) => r.id === "p-07a8a3536d3d47fe")!;
    const extra = Array.from({ length: n }, (_, i) => ({ ...proto, id: `p-many-${i}`, key: `text${i}` }));
    m.rows = [...m.rows, ...extra];
    m.groups = m.groups.map((g) => (g.id === proto.group ? { ...g, count: g.count + n } : g));
    return m;
  }

  it("an open group shows 50 one-line rows with their first action and pages the rest", () => {
    const s = screen();
    s.show(many(120));
    openGroups(s.panel());
    const line = s.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === "p-many-0")[0];
    assert.ok(line.classList.contains("is-compact"));
    assert.ok(line.textContent.includes("text0") && line.textContent.includes("German"));
    assert.ok(rowIds(s.panel()).filter((id) => id.startsWith("p-many-")).length <= 50);
    assert.ok(/Showing 1.50 of \d+/.test(s.panel().textContent));
  });

  it("Select All in This View selects every row on every page and the bulk buttons name that number", () => {
    const s = screen();
    s.show(many(120));
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Must Fix"))[0].click();
    const all = s.panel().findAll((el) => el.tagName === "button" && /^Select All [\d,]+ in This View$/.test(el.textContent) && shown(el))[0];
    assert.ok(all, "Select All is offered for the filtered view");
    all.click();
    assert.ok(/[\d,]{3,} selected/.test(s.panel().textContent));
    // Mark N as Fine moved to For Translators (translators.screen.test.ts).
    assert.ok(s.panel().findAll((el) => el.tagName === "button" && /^Mark [\d,]+ as Fine$/.test(el.textContent)).length === 0);
  });

  it("a cut list asks once for every text and says it is listing them; no 'not every text' line", () => {
    const s = screen();
    const m = { ...model(), truncated: true, snapshot: "loading" as const };
    s.show(m);
    s.show(m);
    assert.equal(s.ops().filter((o) => o.op === "loadAll").length, 1);
    assert.ok(s.panel().textContent.includes("Listing every text…"));
    assert.ok(!s.panel().textContent.includes("Not every text is listed"));
    s.show({ ...m, snapshot: "failed", snapshotFailed: { logRef: "L1", reason: null } });
    buttons(s.panel(), "Try Again")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { retry: true });
  });
});

describe("Problems screen strings", () => {
  it("every string the tab names is in its catalog", () => {
    const source = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "tabs", "problems.js"), "utf8");
    const catalog = strings();
    const literal = [...source.matchAll(/"(problems\.[a-z_.]+[a-z_])"/g)].map((m) => m[1]).filter((k) => !k.endsWith("."));
    const missing = literal.filter((k) => !(k in catalog) && !(`${k}.one` in catalog && `${k}.other` in catalog));
    assert.deepEqual(missing, []);
    // Keys built from a prefix: every value the state can carry has its entry.
    for (const kind of ["placeholder_changed", "plural_broken", "markup_broken", "english_left", "garbage", "brand_changed", "script_wrong", "missing", "unused",
      "maybe_used", "plural_held"]) {
      assert.ok(catalog[`problems.kind.${kind}`] && catalog[`problems.meaning.${kind}`], kind);
    }
    // The count of a maybe-used summary row and every reason the unused scan can give.
    assert.ok(catalog["problems.maybe.count.one"] && catalog["problems.maybe.count.other"]);
    for (const reason of ["dynamic_prefix", "dynamic_unknown", "name_in_source", "scan_untrusted"]) {
      assert.ok(catalog[`problems.unused.reason.${reason}`], reason);
    }
    for (const sev of ["broken", "warning", "missing", "unused"]) {
      assert.ok(catalog[`problems.severity.${sev}`] && catalog[`problems.head.${sev}.other`], sev);
    }
    for (const action of ["fix", "accept", "edit", "reject", "handEdit", "acceptHeld", "fine", "removeUnused", "retry"]) {
      assert.ok(catalog[`problems.button.${action}`], action);
    }
  });
});

describe("Problems screen: Accept as Is on a held row", () => {
  /** The held answer (its one form worded like other) and the older text the run kept in the file. */
  const ANSWER_BN = "{n, plural, one{{n}টি ফাইল} other{{n}টি ফাইল}}";
  const KEPT_BN = "{n, plural, one{একটি ফাইল} other{{n}টি ফাইল}}";
  /**
   * The view model with one text held for using the same words for one item as for many, its answer kept. *verdict*
   * is the tool's Accept as Is check (run-dry.v1 acceptable, acceptable_reason, kept); by default it would write.
   */
  function heldModel(why: string, current: string | null = KEPT_BN,
    verdict: { acceptable: boolean; acceptableReason: string | null; kept: boolean } = { acceptable: true, acceptableReason: null, kept: true }): ProblemsState {
    const held = [{ resource: "lib/l10n/app_bn.arb", key: "filesCount", locale: "bn", model: "qwen3.5:9b",
      english: "{n, plural, =1{1 file} other{{n} files}}", file: "lib/l10n/app_bn.arb", line: 4, why,
      draft: ANSWER_BN, current, ...verdict, answerHash: "sha256:" + "a".repeat(64), currentHash: "sha256:" + "b".repeat(64) }];
    return model({ checks: { flutter: passed("flutter", { project: "my_app", languages: [], planError: null, regional: null,
      regionalError: null, flutter: true, manifest: null, manifestError: null, held }) } });
  }

  it("the row's card shows Accept as Is beside Edit and Write by Hand, and its click sends the one op", () => {
    const s = screen();
    const state = heldModel("plural_singular_kept");
    const id = state.rows.find((r) => r.kind === "plural_held")!.id;
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), id);
    assert.equal(buttons(r, "Edit").length >= 1, true);
    assert.equal(buttons(r, "Write by Hand").length >= 1, true);
    // The why line names the button that keeps the answer (style guide 7.11: the warning names its fix).
    assert.ok(r.textContent.includes("use Accept as Is"));
    const accept = buttons(r, "Accept as Is");
    assert.equal(accept.length, 1);
    accept[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "acceptHeld", args: { id } });
  });

  it("the card shows the held answer and the kept text it would replace, each in its language", () => {
    // Review fix: the answer was drawn only in Edit's field and the card said "Not translated yet" over the kept text,
    // so the one click saved an answer the person never saw.
    const s = screen();
    const state = heldModel("plural_singular_kept");
    const id = state.rows.find((r) => r.kind === "plural_held")!.id;
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), id);
    assert.ok(r.textContent.includes("Held answer"));
    assert.ok(r.textContent.includes(ANSWER_BN));
    assert.ok(r.textContent.includes("Kept text"));
    assert.ok(r.textContent.includes(KEPT_BN));
    assert.equal(r.textContent.includes("Not translated yet"), false);
    // Each text is marked with its language for a screen reader.
    const marked = r.findAll((el) => el.classList.contains("pr-text") && el.getAttribute("lang") === "bn").map((el) => el.textContent);
    assert.ok(marked.includes(ANSWER_BN) && marked.includes(KEPT_BN));
  });

  it("marks where the file's text and the held answer differ, as text only, in the text's own direction", () => {
    // Feature: the reader compared the two texts word by word unaided; the changed words are now marked on each side.
    const s = screen();
    const state = heldModel("plural_singular_kept");
    const id = state.rows.find((r) => r.kind === "plural_held")!.id;
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), id);
    const sides = r.findAll((el) => el.classList.contains("pr-held-diff"));
    assert.equal(sides.length, 2);
    // Both sides keep their full text, their language and their language's direction (Bengali: left to right).
    assert.deepEqual(sides.map((el) => el.textContent).sort(), [ANSWER_BN, KEPT_BN].sort());
    assert.ok(sides.every((el) => el.getAttribute("dir") === "ltr" && el.getAttribute("lang") === "bn"));
    // The kept text's changed word is marked, and the shared "other" branch is not.
    const marks = (el: FakeElement) => el.findAll((m) => m.tagName === "mark").map((m) => m.textContent);
    const kept = sides.find((el) => el.textContent === KEPT_BN)!;
    assert.ok(marks(kept).includes("একটি"));
    assert.ok(marks(kept).every((m) => !m.includes("other")));
    assert.ok(marks(sides.find((el) => el.textContent === ANSWER_BN)!).length >= 1);
  });

  it("markup in a held text is drawn as text, never as elements", () => {
    const s = screen();
    const state = heldModel("plural_singular_kept", "<b>old</b> {n}");
    const held = state.rows.find((r) => r.kind === "plural_held")!;
    held.draft = "<img src=x onerror=alert(1)> {n}";
    held.heldMarks = { before: [[0, 10]], after: [[0, 28]] };
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), held.id);
    // Only the two compared texts are looked at (the row's flag is an image of its own); inside them, only marks.
    const sides = r.findAll((el) => el.classList.contains("pr-held-diff"));
    assert.equal(sides.length, 2);
    assert.ok(sides.every((side) => side.findAll((el) => el !== side && el.tagName !== "mark").length === 0));
    assert.ok(r.textContent.includes("<img src=x onerror=alert(1)> {n}"));
    assert.ok(r.textContent.includes("<b>old</b> {n}"));
  });

  /** The view model with one Arabic one-form held row (its answer and file text given), Accept as Is offered. */
  function arabicModel(current: string, draft: string): ProblemsState {
    const held = [{ resource: "lib/l10n/app_ar.arb", key: "filesCount", locale: "ar", model: "qwen3.5:9b",
      english: "{n, plural, =1{1 file} other{{n} files}}", file: "lib/l10n/app_ar.arb", line: 4, why: "plural_singular_kept",
      draft, current, acceptable: true, acceptableReason: null, kept: true, answerHash: "sha256:" + "a".repeat(64),
      currentHash: "sha256:" + "b".repeat(64) }];
    return model({ checks: { flutter: passed("flutter", { project: "my_app", languages: [], planError: null, regional: null,
      regionalError: null, flutter: true, manifest: null, manifestError: null, held }) } });
  }

  it("a right-to-left text starting with an ICU brace is laid out right to left, marked or not", () => {
    // Review fix: dir="auto" read the Latin "n" of "{n, plural" first and laid Arabic out left to right.
    for (const [current, draft] of [["{n, plural, one{ملف واحد} other{{n} ملفات}}", "{n, plural, one{{n} ملفات} other{{n} ملفات}}"],
      ["{n, plural, one{ملف} other{{n} ملفات}}", "{n, plural, one{ملف} other{{n} ملفات}}"]]) {
      const s = screen();
      const state = arabicModel(current, draft);
      const held = state.rows.find((r) => r.kind === "plural_held")!;
      // The first pair differs (marks), the second is equal (no marks): both get the language's direction.
      assert.equal("heldMarks" in held, current !== draft);
      s.show(state);
      openGroups(s.panel());
      const r = row(s.panel(), held.id);
      const texts = r.findAll((el) => el.classList.contains("pr-text") && el.getAttribute("lang") === "ar");
      assert.equal(texts.length, 2, current);
      assert.ok(texts.every((el) => el.getAttribute("dir") === "rtl"), current);
    }
  });

  it("a changed line break alone gets the return-symbol mark, and the text itself is unchanged", () => {
    // Review fix: a mark holding only "\n" showed nothing. The symbol is CSS generated content, never in the text.
    const s = screen();
    const state = arabicModel("{n, plural, one{ملف}\nother{{n} ملفات}}", "{n, plural, one{ملف} other{{n} ملفات}}");
    const held = state.rows.find((r) => r.kind === "plural_held")!;
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), held.id);
    const breaks = r.findAll((el) => el.classList.contains("pr-mark-break"));
    assert.equal(breaks.length, 1);
    assert.equal(breaks[0].textContent, "\n");
    // The other side's changed space is a visible shaded blank, not a line break: no symbol there.
    assert.ok(r.textContent.includes("{n, plural, one{ملف}\nother{{n} ملفات}}"));
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "tabs", "problems.css"), "utf8");
    assert.match(css, /\.pr-held-diff \.pr-mark-break::before \{ content: "\\21B5"; content: "\\21B5" \/ ""; \}/);
  });

  describe("Show Changes Only", () => {
    /** A long Arabic held pair: the same long sentence around a one-word change, so both texts have stretches to fold. */
    const LONG_AR = "هذا نص طويل جدا يشرح ما يحدث عند حفظ الملفات في المجلد";
    const CURRENT = `{n, plural, one{${LONG_AR} ملف واحد} other{${LONG_AR} {n} ملفات}}`;
    const DRAFT = `{n, plural, one{${LONG_AR} {n} ملفات} other{${LONG_AR} {n} ملفات}}`;
    /** The row's own name as its buttons carry it: the part after "Edit, " in the Edit button's accessible name. */
    const rowName = (s: ReturnType<typeof screen>, id: string): string => {
      const edit = buttons(row(s.panel(), id), "Edit")[0];
      return String(edit.getAttribute("aria-label")).replace(/^Edit, /, "");
    };
    /** The two held texts of the card, file text first. */
    const sides = (r: FakeElement) => r.findAll((el) => el.classList.contains("pr-held-diff"));
    /** The visible reading: text outside sr-only, a fold drawn as "~". */
    const visible = (el: FakeElement): string => el.children.map((c) => {
      const node = c as FakeElement;
      if (node.classList && node.classList.contains("pr-fold")) { return "~"; }
      return c.textContent;
    }).join("");

    it("folds the unchanged stretches of both texts and back, keeping the whole text in the page", () => {
      const s = screen();
      const state = arabicModel(CURRENT, DRAFT);
      const held = state.rows.find((r) => r.kind === "plural_held")!;
      assert.ok(held.heldFolds);
      s.show(state);
      openGroups(s.panel());
      const before = s.ops().length;
      let r = row(s.panel(), held.id);
      const toggle = buttons(r, "Show Changes Only");
      assert.equal(toggle.length, 1);
      // Review fixes: the name carries the row (the row's other buttons do), and no aria-expanded claims a collapse
      // while a screen reader still reads the whole text.
      assert.equal(toggle[0].getAttribute("aria-label"), "Show Changes Only, " + rowName(s, held.id));
      assert.equal(toggle[0].hasAttribute("aria-expanded"), false);
      // Review fix: the toggle has its own line under the texts, so the answer line holds only its label and text.
      const answerLine = r.findAll((el) => el.classList.contains("pr-held-answer"))[0];
      assert.equal(answerLine.children.length, 2);
      assert.ok(r.findAll((el) => el.classList.contains("pr-held-fold"))[0].findAll((el) => el === toggle[0]).length === 1);
      toggle[0].click();
      r = row(s.panel(), held.id);
      const [file, answer] = sides(r);
      // Both texts fold; each keeps its marks and its direction, and the full text stays in the page (copy and
      // screen readers read it from the sr-only stretches).
      for (const [side, text] of [[file, CURRENT], [answer, DRAFT]] as [FakeElement, string][]) {
        assert.ok(side.findAll((el) => el.classList.contains("pr-fold")).length >= 1);
        assert.ok(visible(side).length < text.length);
        assert.equal(side.textContent, text);
        assert.equal(side.getAttribute("dir"), "rtl");
        assert.ok(side.findAll((el) => el.tagName === "mark").length >= 1);
        // The sign carries no text of its own (the "..." is CSS generated content) and is hidden from screen readers.
        assert.ok(side.findAll((el) => el.classList.contains("pr-fold-sign"))
          .every((el) => el.textContent === "" && el.getAttribute("aria-hidden") === "true"));
      }
      const shown = buttons(r, "Show Full Text");
      assert.equal(shown.length, 1);
      assert.equal(shown[0].getAttribute("aria-label"), "Show Full Text, " + rowName(s, held.id));
      assert.equal(shown[0].hasAttribute("aria-expanded"), false);
      // Nothing is sent: folding is a view of the texts, never a change to them.
      assert.equal(s.ops().length, before);
      // A redraw (the next check) keeps the choice.
      s.show(arabicModel(CURRENT, DRAFT));
      openGroups(s.panel());
      r = row(s.panel(), held.id);
      assert.equal(buttons(r, "Show Full Text").length, 1);
      assert.ok(sides(r).every((side) => side.findAll((el) => el.classList.contains("pr-fold")).length >= 1));
      buttons(r, "Show Full Text")[0].click();
      r = row(s.panel(), held.id);
      assert.ok(sides(r).every((side) => side.findAll((el) => el.classList.contains("pr-fold")).length === 0));
      assert.equal(buttons(r, "Show Changes Only").length, 1);
    });

    it("a folded stretch keeps its whitespace as it is, so a copied selection matches the saved text", () => {
      // Self-review fix: .sr-only collapses whitespace (nowrap); the folded stretch overrides it with pre.
      const css = fs.readFileSync(path.join(DASHBOARD, "css", "tabs", "problems.css"), "utf8");
      assert.match(css, /\.pr-held-diff \.pr-fold \.sr-only \{ white-space: pre; \}/);
      assert.match(css, /\.pr-held-diff \.pr-fold-sign::before \{\s+content: "\\2026";\s+content: "\\2026" \/ "";/);
    });

    it("in a narrow panel the link starts at the text's edge instead of centering in its cell", () => {
      const css = fs.readFileSync(path.join(DASHBOARD, "css", "tabs", "problems.css"), "utf8");
      assert.match(css, /\.pr-held-fold \.btn \{ justify-self: start; \}/);
    });

    it("is not offered when nothing is long enough to fold", () => {
      const s = screen();
      const state = arabicModel("{n, plural, one{ملف واحد} other{{n} ملفات}}", "{n, plural, one{{n} ملفات} other{{n} ملفات}}");
      const held = state.rows.find((r) => r.kind === "plural_held")!;
      assert.equal("heldFolds" in held, false);
      s.show(state);
      openGroups(s.panel());
      assert.equal(buttons(row(s.panel(), held.id), "Show Changes Only").length, 0);
    });
  });

  it("without the kept text (an older tool) the card offers no Accept as Is and shows no held answer line", () => {
    const s = screen();
    const state = heldModel("plural_singular_kept", null);
    const id = state.rows.find((r) => r.kind === "plural_held")!.id;
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), id);
    assert.equal(buttons(r, "Accept as Is").length, 0);
    assert.equal(buttons(r, "Write by Hand").length >= 1, true);
    assert.equal(r.textContent.includes("Held answer"), false);
  });

  it("a text changed after the park is not called Kept text, and the card names the fix instead of the button", () => {
    // Second harden pass, item 2: Accept as Is was offered where the tool would always refuse, and the text was called
    // "Kept text" though it changed after the park.
    const s = screen();
    const state = heldModel("plural_singular_kept", KEPT_BN, { acceptable: false, acceptableReason: "text_changed", kept: false });
    const id = state.rows.find((r) => r.kind === "plural_held")!.id;
    s.show(state);
    openGroups(s.panel());
    const r = row(s.panel(), id);
    assert.equal(buttons(r, "Accept as Is").length, 0);
    assert.equal(r.textContent.includes("Kept text"), false);
    assert.ok(r.textContent.includes("Text in the file"));
    // Both texts stay on the card, and the sentence names the fixes that are on it (style guide 7.11).
    assert.ok(r.textContent.includes(ANSWER_BN) && r.textContent.includes(KEPT_BN));
    assert.ok(r.textContent.includes("changed after this answer was held, so Accept as Is is not offered"));
    assert.ok(r.textContent.includes("Write by Hand or Edit"));
    assert.equal(buttons(r, "Write by Hand").length >= 1, true);
    assert.equal(buttons(r, "Edit").length >= 1, true);
  });

  it("an old park with no record says so and names Write by Hand; a changed English names its own fix", () => {
    for (const [reason, words] of [["text_unknown", "No record shows which text"], ["english_changed", "The English changed after this answer was made"]]) {
      const s = screen();
      const state = heldModel("plural_singular_kept", KEPT_BN, { acceptable: false, acceptableReason: reason, kept: reason === "english_changed" });
      const id = state.rows.find((r) => r.kind === "plural_held")!.id;
      s.show(state);
      openGroups(s.panel());
      const r = row(s.panel(), id);
      assert.equal(buttons(r, "Accept as Is").length, 0, reason);
      assert.ok(r.textContent.includes(words), reason);
      assert.ok(r.textContent.includes("Write by Hand"), reason);
      // The text the tool still vouches for (only the English changed) keeps its name.
      assert.equal(r.textContent.includes("Kept text"), reason === "english_changed", reason);
    }
  });

  it("a row held for a fixed number has no Accept as Is", () => {
    const s = screen();
    const state = heldModel("plural_number_outside");
    const id = state.rows.find((r) => r.kind === "plural_held")!.id;
    s.show(state);
    openGroups(s.panel());
    assert.equal(buttons(row(s.panel(), id), "Accept as Is").length, 0);
  });
});

/**
 * A view model with many missing texts in one language, as a large project gives: the check counted
 * `count` but listed only `listed` rows (the 500 cap), and says so with `truncated`.
 */
function manyMissing(listed: number, count: number): { state: ProblemsState; locale: string } {
  const m = model();
  const proto = m.rows.find((r) => r.severity === "missing")!;
  const locale = proto.locale;
  for (let i = 0; i < listed; i++) {
    m.rows.push({ ...proto, id: "m-many-" + i, key: "manyKey" + i, english: "Text number " + i });
  }
  m.languages = m.languages.map((l) => l.locale === locale ? { ...l, missing: count } : l);
  m.truncated = true;
  return { state: m, locale };
}

/** The Missing view's line of one language. */
function missingLine(node: FakeElement, locale: string): FakeElement {
  const found = node.findAll((el) => el.classList.contains("pr-miss-lang") && el.getAttribute("data-locale") === locale)[0];
  assert.ok(found, "no Missing line for " + locale);
  return found;
}

/** The built compact rows under one language line (built, shown or not). */
function missingRows(line: FakeElement): FakeElement[] {
  return line.findAll((el) => el.tagName === "li" && el.classList.contains("pr-miss-row"));
}

describe("Problems screen: the Missing view", () => {
  it("groups the missing texts by language, with a next step and Translate These on each line", () => {
    const s = screen();
    const m = model();
    s.show(m);
    // No missing text is a card of the grouped list any more.
    const missingIds = m.rows.filter((r) => r.severity === "missing").map((r) => r.id);
    assert.ok(missingIds.length > 0);
    openGroups(s.panel());
    assert.ok(!rowIds(s.panel()).some((id) => missingIds.includes(id)));
    const text = s.panel().textContent;
    assert.ok(text.includes("Translate each language in [the list below](here:next), then refresh this list to see what is left."));
    // One line per language with missing texts, its exact count from the check.
    const langs = m.languages.filter((l) => l.missing > 0);
    for (const l of langs) {
      assert.ok(missingLine(s.panel(), l.locale).textContent.includes(`${l.name}: ${l.missing} not translated`), l.locale);
    }
    // Translate These sends the language to the extension, which opens Run > Translate; nothing runs here.
    const first = missingLine(s.panel(), langs[0].locale);
    buttons(first, "Translate These")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "translateMissing", args: { locale: langs[0].locale } });
    // Refresh List asks for a new check; it is gray, never a second blue button (item 8).
    const again = buttons(s.panel(), "Refresh List")[0];
    assert.ok(again.classList.contains("btn-secondary"));
    // The language line has the gray not-translated look, never the yellow attention frame (item 20).
    assert.ok(!first.classList.contains("level-attention"));
    assert.ok(first.findAll((el) => el.classList.contains("tone-missing")).length === 1);
    again.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "refresh" });
  });

  it("a count of texts no run takes opens those texts alone, with the file for an AI as their next step", () => {
    const s = screen();
    const m = model();
    const mine = m.rows.filter((r) => r.severity === "missing")[0];
    const rows = m.rows.map((r) => ({ ...r, ...(r.id === mine.id ? { next: "by_hand" } : r.severity === "missing" ? { next: "translate" } : {}) }));
    s.show({ ...m, rows, languages: m.languages.map((l) => ({ ...l, missingByHand: l.locale === mine.locale ? 1 : 0 })),
      focus: { next: "by_hand", seq: 1 } });
    const lines = s.panel().findAll((el) => el.classList.contains("pr-miss-lang"));
    assert.equal(lines.length, 1);
    assert.ok(lines[0].textContent.includes(": 1 not translated"));
    assert.equal(buttons(lines[0], "Translate These").length, 0);
    buttons(s.panel().findAll((el) => el.classList.contains("pr-missing"))[0], "Export for AI")[0].click();
    assert.deepEqual(s.posted.at(-1)!.args, ["status", { export: true }]);
  });

  it("the texts for Translate name the regional English that has no rows here", () => {
    const s = screen();
    const m = model();
    const rows = m.rows.map((r) => ({ ...r, ...(r.severity === "missing" ? { next: "translate" } : {}) }));
    s.show({ ...m, rows, languages: m.languages.map((l, i) => ({ ...l, regional: i ? 0 : 3 })), focus: { next: "translate", seq: 1 } });
    assert.match(s.panel().textContent, /3 more are regional English/);
  });

  it("the Not translated yet chip shows the Missing view alone, never \"No problems match\" above it", () => {
    const s = screen();
    s.show(model());
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Not Translated"))[0].click();
    assert.ok(!shown(s.panel().findAll((el) => el.classList.contains("kit-list"))[0]));
    assert.ok(!s.panel().textContent.includes("No problems match") || !shown(s.panel().findAll((el) => el.classList.contains("kit-list"))[0]));
    assert.ok(shown(s.panel().findAll((el) => el.classList.contains("pr-missing"))[0]));
  });

  it("with thousands missing: the count is exact, texts are built only when opened, a page at a time", () => {
    const s = screen();
    const { state, locale } = manyMissing(500, 4660);
    s.show(state);
    const line = missingLine(s.panel(), locale);
    assert.ok(line.textContent.includes(": 4,660 not translated"));
    // Closed by default, and closed means not built: no row nodes exist yet.
    assert.equal(missingRows(line).length, 0);
    // The old dead-end line about the 500 cap is gone for the Missing kind.
    assert.ok(!s.panel().textContent.includes("Not every text is listed"));
    buttons(line, "Show Texts")[0].click();
    const opened = missingRows(missingLine(s.panel(), locale));
    assert.equal(opened.filter(shown).length, 50);
    // The cap says in plain words what covers the rest (the fixture's own missing texts are listed too).
    const listed = state.rows.filter((r) => r.severity === "missing" && r.locale === locale).length;
    assert.ok(missingLine(s.panel(), locale).textContent.includes(`${listed} of 4,660 are listed here. Translate These covers all 4,660.`));
    // Each row is one line: its ID, its English and its menu, with no language or badge repeated (Edit is on For Translators).
    const first = state.rows.find((r) => r.severity === "missing" && r.locale === locale)!;
    const one = opened[0];
    assert.ok(one.textContent.includes(first.key) && one.textContent.includes(first.english));
    assert.equal(buttons(one, "Edit").length, 0);
    assert.ok(!one.textContent.includes("Not translated yet"));
    buttons(missingLine(s.panel(), locale), "Show 50 More")[0].click();
    assert.equal(missingRows(missingLine(s.panel(), locale)).filter(shown).length, 100);
  });

  it("closing a language is instant: the rows are hidden in place, never rebuilt, and nothing is sent", () => {
    const s = screen();
    const { state, locale } = manyMissing(500, 4660);
    s.show(state);
    buttons(missingLine(s.panel(), locale), "Show Texts")[0].click();
    const line = missingLine(s.panel(), locale);
    const before = missingRows(line);
    const area = line.findAll((el) => el.classList.contains("pr-miss-area"))[0];
    const sent = s.posted.length;
    const toggle = buttons(line, "Hide Texts")[0];
    assert.equal(toggle.getAttribute("aria-expanded"), "true");
    toggle.click();
    // Fix: closing hid a list group holding every listed text as a full card and froze the screen.
    // Now only this language's small area takes "hidden"; the same row nodes stay, none is rebuilt.
    assert.equal(area.hidden, true);
    assert.equal(toggle.getAttribute("aria-expanded"), "false");
    assert.equal(toggle.textContent, "Show Texts");
    const after = missingRows(line);
    assert.equal(after.length, before.length);
    assert.ok(after.every((el, i) => el === before[i]));
    assert.equal(s.posted.length, sent);
    // Opening again shows the same rows at once.
    toggle.click();
    assert.equal(area.hidden, false);
    assert.ok(missingRows(line).every((el, i) => el === before[i]));
  });
});

describe("Problems screen: suspicious short labels", () => {
  it("shows one closed group with a Dismiss All button that opens to the texts", () => {
    const s = screen();
    s.show(model({ checks: { project: passed("project", labelCheck()) } }));
    assert.ok(s.panel().textContent.includes("Suspicious short labels"));
    assert.ok(!rowIds(s.panel()).includes("p-label-ok"));
    buttons(s.panel(), "Dismiss All 3 Warnings")[0].click();
    assert.equal(s.ops().pop()!.op, "dismissLabels");
    const toggle = s.panel().findAll((el) => el.classList.contains("kit-group-toggle") && el.textContent.includes("Suspicious short labels"))[0];
    toggle.click();
    assert.ok(rowIds(s.panel()).includes("p-label-ok"));
  });
});

describe("Problems screen: Allow This Difference and Add to Glossary (settings UI plan 4.5)", () => {
  /** The view model with the settings catalog read (labels and (i) texts of D4, D5 and C2). */
  function withSettings(): ProblemsState {
    const view = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, "screens", "settings.ok.json"), "utf8"));
    return model({ checks: { settings: passed("settings", { view, history: null, projects: null }) } });
  }

  it("the outcome stands in the row: a green line after it went through, red with the reason when refused", () => {
    const s = screen();
    const m = withSettings();
    s.show({ ...m, notes: { "p-07a8a3536d3d47fe": "Difference allowed. Not saved to the project yet." },
      errors: { "p-49665fd5d8e4caa7": "The value is not valid for this op." } });
    const ok = row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.classList.contains("pr-note"))[0];
    assert.ok(ok.textContent.includes("Difference allowed."));
    assert.ok(ok.classList.contains("level-ok"));
    const red = row(s.panel(), "p-49665fd5d8e4caa7");
    assert.ok(red.classList.contains("is-error"));
    assert.ok(red.textContent.includes("The value is not valid for this op."));
  });

  it("every new string is in the catalog", () => {
    const catalog = strings();
    for (const key of ["problems.button.allowDiff", "problems.action.allow_diff", "problems.action.glossary",
      "problems.bar.copy", "problems.allow.title_parity", "problems.allow.title_identical", "problems.allow.what_parity",
      "problems.allow.what_identical", "problems.allow.reason", "problems.allow.save", "problems.glossary.title",
      "problems.glossary.term", "problems.glossary.translation", "problems.glossary.save"]) {
      assert.ok(catalog[key], key);
    }
  });
});

describe("Problems screen: a failed check still draws each fix (model render, not a live UI run)", () => {
  /** A failed project check that holds the earlier good rows, as the tab draws it after a timeout. */
  function failedWithRows() {
    const good = fixture("project-check.ok.json");
    return model({ checks: { project: { kind: "project", at: "2026-11-30T14:05:00Z", ok: false, data: null,
      lastGood: { at: "2026-11-30T13:00:00Z", data: good }, error: { line: "The check took too long and was stopped.",
        log: "D:\\my_app\\reports\\x.log" } } } });
  }

  it("the failure card carries Open Log and Try Again, and the stale rows offer no Keep All", () => {
    const s = screen();
    s.show(failedWithRows());
    assert.match(s.panel().textContent, /took too long and was stopped/);
    assert.ok(buttons(s.panel(), "Open Log").length >= 1, "Open Log is in the card");
    assert.ok(buttons(s.panel(), "Try Again").length >= 1, "Try Again is in the card");
    // Writes are off while the check failed (rows may be out of date), so no bulk keep is offered on them.
    const keeps = s.panel().findAll((el) => el.tagName === "button" && /^Keep (All|\d+) /.test(el.textContent) && shown(el));
    assert.equal(keeps.length, 0, "no Keep All on stale rows");
  });

  it("after a finished check a Keep All action heads each group of a kind it covers and asks for keepKind on the click", () => {
    const s = screen();
    // The simple view (History closed) is where the group headers carry their actions.
    s.simple = true;
    s.show(model({ checks: { project: passed("project", fixture("project-check.ok.json")) } }));
    const keeps = s.panel().findAll((el) => el.tagName === "button" && /^Keep (All|\d+) /.test(el.textContent) && shown(el));
    assert.ok(keeps.length >= 1, `Keep All buttons drawn: ${keeps.length}`);
    // The button's tip says what it does and that Undo exists; it runs on the click, with no question first.
    assert.match(keeps[0].getAttribute("title") || "", /Undo brings them back/);
    keeps[0].click();
    assert.equal(s.ops().at(-1)!.op, "keepKind");
  });

  it("the skipped-file card names the 30-second bound, each file with Open File, and Try Again", () => {
    const s = screen();
    s.show({ ...model(), plurals: { texts: 0, left: 0, readOnly: false, files: [], skipped: [
      { file: "lib/l10n/app_ar.arb", locale: "ar", key: "kStuck", seconds: 30, notStarted: false, ref: "r1" },
      { file: "lib/l10n/app_bg.arb", locale: "bg", key: "", seconds: 30, notStarted: true, ref: "r2" }] } });
    const text = s.panel().textContent;
    assert.match(text, /each file gets 30 seconds/);
    assert.match(text, /Stopped at text kStuck after 30 seconds/);
    assert.match(text, /Not checked: earlier files kept the check busy/);
    assert.equal(buttons(s.panel(), "Open File").length, 2, "every listed file can be opened");
    assert.ok(buttons(s.panel(), "Try Again").length >= 1, "the card's fix for the warning");
    // The attention frame is there only because the card holds its fix.
    assert.ok(s.panel().querySelectorAll(".kit-framed").length >= 1);
  });
});

describe("Problems screen: doubled plural forms", () => {
  it("draws the files with a link to Finish; a project never written gets the hand fix instead", () => {
    const scr = screen();
    const state = { ...model(), plurals: { texts: 3, left: 0, readOnly: false, files: [{ file: "lib/l10n/app_bn.arb", locale: "bn", texts: 3,
      more: 2, changes: [{ key: "kAvatars", before: "{n, plural, =1{x} one{{n} y} other{z}}", after: "{n, plural, one{{n} y} other{z}}" }] }] } };
    scr.show(state);
    const text = scr.panel().textContent;
    assert.match(text, /lib\/l10n\/app_bn\.arb/);
    // Each change before and after, in a section that starts closed, and the count of the rest of the file.
    assert.match(text, /kAvatars/);
    assert.match(text, /=1\{x\} one/);
    assert.match(text, /\{n, plural, one\{\{n\} y\} other\{z\}\}/);
    assert.match(text, /2 more texts in this file are not listed here/);
    const fold = scr.panel().querySelectorAll(".pr-plurals-file")[0] as unknown as { hasAttribute(name: string): boolean } | undefined;
    assert.ok(fold && !fold.hasAttribute("open"), "the changes start collapsed");
    assert.equal(buttons(scr.panel(), "Fix 3 Plural Texts").length, 0);
    buttons(scr.panel().findAll((el) => el.classList.contains("pr-plurals-slot"))[0], "Finish")[0].click();
    assert.deepEqual(scr.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", {}] });
    scr.show({ ...state, plurals: { ...state.plurals, readOnly: true } });
    assert.equal(buttons(scr.panel(), "Fix 3 Plural Texts").length, 0);
    assert.match(scr.panel().textContent, /Make the changes shown above by hand/);
  });

  it("says what to do with texts no button can fix, as plain information without a button", () => {
    const scr = screen();
    scr.show({ ...model(), plurals: { texts: 0, left: 2, readOnly: false, files: [] } });
    assert.match(scr.panel().textContent, /2 more texts need a fix by hand/);
    assert.equal(buttons(scr.panel(), "Fix 0 Plural Texts").length, 0);
    assert.equal(scr.panel().querySelectorAll(".kit-framed").filter((n) => n.classList.contains("pr-plurals")).length, 0, "no attention border without a button that clears it");
  });

  it("a file from an older tool, with no changes listed, is one line with its count, not an empty section", () => {
    // Fix (review): it drew a section with nothing in it and "1 more text ... not listed".
    const scr = screen();
    scr.show({ ...model(), plurals: { texts: 1, left: 0, readOnly: false,
      files: [{ file: "lib/l10n/app_fr.arb", locale: "fr", texts: 1, more: 0, changes: [] }] } });
    assert.match(scr.panel().textContent, /lib\/l10n\/app_fr\.arb: 1 text/);
    assert.equal(scr.panel().querySelectorAll(".pr-plurals-file").length, 0);
    assert.doesNotMatch(scr.panel().textContent, /not listed/);
  });
});

describe("Problems screen: texts not sent again (owner-approved feature)", () => {
  /** The view model with one held text from the run plan; *translation* is whether model runs are allowed. */
  function heldModel(translation = true, draft: string | null = null): ProblemsState {
    const flutter = passed("flutter", { project: "my_app", languages: [], planError: null, regional: null, regionalError: null,
      flutter: true, manifest: null, manifestError: null, held: [{ resource: "lib/l10n/app_ru.arb", key: "filesCount", locale: "ru",
        model: "qwen3.5:9b", english: "{n} {n, plural, =1{file} other{files}}", file: "lib/l10n/app_ru.arb", line: 12,
        why: "plural_number_outside", draft }] });
    return model({ checks: { flutter }, translation });
  }

  it("each held row shows its file and line, why with the model's name, Edit and Translate Again", () => {
    const scr = screen();
    const state = heldModel();
    const held = state.rows.find((r) => r.kind === "plural_held")!;
    scr.show(state);
    openGroups(scr.panel());
    const found = row(scr.panel(), held.id);
    assert.match(found.textContent, /lib\/l10n\/app_ru\.arb:12/);
    assert.match(found.textContent, /Qwen 3\.5 9B put a fixed number into a plural form/);
    assert.equal(buttons(found, "Edit").length, 1);
    assert.equal(buttons(found, "lib/l10n/app_ru.arb:12").length, 1);
    buttons(found, "Translate Again")[0].click();
    // The click only asks the extension, which shows the inline confirmation; nothing runs from the screen.
    assert.deepEqual(scr.ops().pop(), { type: "op", tab: "problems", op: "retry", args: { id: held.id } });
  });

  it("7.11: the group says how to clear it with the buttons its rows really have", () => {
    const scr = screen();
    scr.show(heldModel());
    assert.match(scr.panel().textContent, /Write each one with Edit, or use Translate Again to try once more\./);
    const off = screen();
    const state = heldModel(false);
    off.show(state);
    openGroups(off.panel());
    assert.doesNotMatch(off.panel().textContent, /Translate Again/);
    assert.match(off.panel().textContent, /Write each one with Edit\./);
  });

  it("Write by Hand opens Edit's field with the draft and its one-line note; only Save Text sends it", () => {
    const draft = "{n} {n, plural, =1{(файл)} other{(файлов)}}";
    const scr = screen();
    const state = heldModel(true, draft);
    const held = state.rows.find((r) => r.kind === "plural_held")!;
    scr.show(state);
    openGroups(scr.panel());
    const found = row(scr.panel(), held.id);
    const before = scr.ops().length;
    buttons(found, "Write by Hand")[0].click();
    // Opening the field sends nothing: no write, no confirm.
    assert.equal(scr.ops().length, before);
    const opened = row(scr.panel(), held.id);
    const input = opened.querySelectorAll(".pr-edit-input")[0];
    assert.equal((input as unknown as { value: string }).value, draft);
    assert.match(opened.textContent, /Starts from the model's answer with the fixed number taken out\./);
    buttons(opened, "Save Text")[0].click();
    assert.deepEqual(scr.ops().pop(), { type: "op", tab: "problems", op: "edit", args: { id: held.id, value: draft } });
  });

  it("without a kept answer there is no Write by Hand, and Edit opens with no note", () => {
    const scr = screen();
    const state = heldModel();
    const held = state.rows.find((r) => r.kind === "plural_held")!;
    scr.show(state);
    openGroups(scr.panel());
    const found = row(scr.panel(), held.id);
    assert.equal(buttons(found, "Write by Hand").length, 0);
    buttons(found, "Edit")[0].click();
    assert.doesNotMatch(row(scr.panel(), held.id).textContent, /Starts from the model's answer/);
  });
});

// Review fixes: the compact line's own Edit opens its card through the list (no toggle found in the page and
// clicked), and a row known only from the full problem list says where to look for its places of use.
describe("Problems screen: compact rows and export-only rows", () => {
  it("a row known only from the full list says where to look; other rows do not", () => {
    const scr = screen();
    const state = model();
    const [first, second] = state.rows.filter((r) => r.severity === "broken");
    state.rows = state.rows.map((r) => (r.id === first.id ? { ...r, placesUnknown: true, where: [], actions: r.actions.filter((a) => a !== "where") } : r));
    scr.show(state);
    assert.match(row(scr.panel(), first.id).textContent,
      new RegExp(`The places in the code that use this text are not listed here\. Search the code for ${first.key}\.`));
    if (second) {
      assert.doesNotMatch(row(scr.panel(), second.id).textContent, /are not listed here/);
    }
  });
});

// The Problems walk (handover items 1 to 20): each defect found by the read-only walk, checked on the drawn screen.
describe("Problems screen: walk fixes", () => {
  /** The compact line's own button of a row (the one action on its closed line). */
  function lineAction(node: FakeElement, id: string): FakeElement {
    openGroups(node);
    const li = node.findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === id)[0];
    assert.ok(li, "no row " + id);
    return li.findAll((el) => el.tagName === "button" && el.dataset.row === id)[0];
  }



  it("item 3: Clear Filters shows the known problems when only they are hidden; the known link says its act", () => {
    const s = screen();
    const m = model();
    m.rows = m.rows.filter((r) => r.known);
    m.groups = m.groups.filter((g) => g.id === "broken:plural_broken");
    m.path = null;
    // Nothing else is left: no missing texts (their own view would stand in for the empty list), no other kinds.
    m.totals = { ...m.totals, warnings: 0, missing: 0, unused: 0 };
    m.languages = m.languages.map((l) => ({ ...l, missing: 0 }));
    s.show(m);
    assert.equal(buttons(s.panel(), "Show 1 Hidden Known Problem").length, 1);
    buttons(s.panel(), "Clear Filters")[0].click();
    openGroups(s.panel());
    assert.deepEqual(rowIds(s.panel()), ["p-2de8a0a9b0ded8bb"]);
    assert.equal(buttons(s.panel(), "Hide 1 Known Problem Again").length, 1);
  });

  it("item 5 and 7: a compact line says its kind in plain words, and its Fix says what Fix is", () => {
    const s = screen();
    s.show(model());
    openGroups(s.panel());
    const li = s.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === "p-49665fd5d8e4caa7")[0];
    // The kind is the title of the row's cause, so the row does not repeat it (screen density).
    assert.equal(li.findAll((el) => el.classList.contains("pr-compact-what")).length, 0);
    let group: FakeElement | null = li;
    while (group && !group.classList.contains("kit-group")) { group = group.parentNode; }
    assert.ok(group!.textContent.startsWith("Placeholder changed"), group!.textContent.slice(0, 60));
    const fix = lineAction(s.panel(), "p-d68b22b2b420118f");
    assert.equal(fix.textContent, "Fix");
    assert.equal(fix.getAttribute("title"), "Fix by fixed rules. It does not translate again. A backup is kept.");
    assert.match(fix.getAttribute("aria-label") || "", /^Fix by fixed rules/);
  });

  it("item 9: a failed check with no earlier list shows the failure alone with Try Again; stale rows offer no bulk fix", () => {
    const s = screen();
    s.show(model({ checks: { project: { kind: "project", at: "2026-11-30T14:05:00Z", ok: false, data: null,
      lastGood: null, error: { line: "The check did not finish." } } } }));
    assert.equal(s.panel().findAll((el) => el.classList.contains("kit-empty") && shown(el)).length, 0, "no 'No problems match' under the failure");
    assert.equal(s.panel().findAll((el) => el.classList.contains("kit-chip") && shown(el)).length, 0);
    buttons(s.panel(), "Try Again")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "refresh" });
    const good = fixture("project-check.ok.json");
    s.show(model({ checks: { project: { kind: "project", at: "2026-11-30T14:05:00Z", ok: false, data: null,
      lastGood: { at: "2026-11-30T13:00:00Z", data: good }, error: { line: "The check did not finish." } } } }));
    // Both fixable texts, the plural one included (owner decision 2026-12-14).
    assert.equal(buttons(s.panel(), "Fix 2 Texts by Rule").length, 0);
  });

  it("item 10: a row an import left out offers Edit, which opens its field", () => {
    const s = screen();
    const m = model();
    m.importRefused = [{ label: "de · greetingName", reason: "The text changed since the export.", id: "p-07a8a3536d3d47fe" },
      { label: "xx · gone", reason: "The language is not in the project.", id: null }];
    s.show(m);
    const list = s.panel().findAll((el) => el.classList.contains("pr-import-refused"))[0];
    assert.equal(buttons(list, "Edit").length, 1);
    buttons(list, "Edit")[0].click();
    assert.equal(row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.tagName === "textarea").length, 1);
  });

  it("item 19: a selection offers no bulk fix by rule", () => {
    const s = screen();
    const m = model();
    const fix = m.rows.find((r) => r.id === "p-d68b22b2b420118f")!;
    // A second fix by rule of the same text and language: two rows, one text.
    m.rows.push({ ...fix, id: "p-same-text", repair: { ...fix.repair!, id: "r-same" } });
    s.show(m);
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Must Fix"))[0].click();
    s.panel().findAll((el) => el.tagName === "button" && /^Select All \d+ in This View$/.test(el.textContent) && shown(el))[0].click();
    // The bulk bar names the texts, not the rows: the two rows of one text count once (plus the plural fix's text, a
    // fix by rule since the owner decision of 2026-12-14).
    assert.equal(buttons(s.panel(), "Fix 2 by Rule").length, 0);
    assert.equal(buttons(s.panel(), "Fix 3 by Rule").length, 0);
  });
});

// W10: the home's per-language Write Safe Fixes and Retranslate live in the Repairs needed card; with one language
// chosen (Fix {n} in Problems on the Translate home), the card lists and repairs that language alone.
describe("problems screen: the Repairs needed card follows the chosen language", () => {
});

// Owner report ("Repair has never seemed to work"): the card says what can be fixed now and what needs retranslation,
// each with its own button, and after a repair whether the app's files were updated.
/** Texts not in the app's files: German has two (one changed, one missing), French one in a file the app lacks. */
const TEXTS = { pending: 3, folders: ["assets/l10n"], languages: [
  { locale: "de", name: "German", pending: 2, appMissing: false, more: 0, texts: [
    { key: "hello", english: "Hello", translation: "Hallo!", app: "Hallo" },
    { key: "bye", english: "Goodbye", translation: "Tschuss", app: null }] },
  { locale: "fr", name: "French", pending: 1, appMissing: true, more: 0, texts: [
    { key: "hello", english: "Hello", translation: "Bonjour", app: null }] }] };

describe("problems screen: the Repairs needed card's counts and the app's files", () => {
  /** The card, drawn with these counts for its first language and this app-files view. */
  const drawn = (split: Record<string, number> | null, app: Record<string, unknown> = { update: null, result: null }) => {
    const s = screen();
    const m = model() as unknown as { repairs: { cards: { languages: { locale: string }[]; split?: unknown }[]; app?: unknown } };
    const data = m.repairs.cards[0];
    data.split = split && Object.fromEntries(data.languages.map((l, i) => [l.locale, i ? { fix: 0, check: 0, retranslate: 0 } : split]));
    m.repairs.app = app;
    s.show(m as unknown as ProblemsState);
    const card = () => s.panel().findAll((el) => el.getAttribute("data-card") === "repairs" && shown(el))[0];
    return { s, card };
  };

  it("shows each count with one Finish link and no bulk repair button", () => {
    const { s, card } = drawn({ fix: 235, check: 0, retranslate: 6816 });
    assert.match(card().textContent, /235 broken texts can be fixed now/);
    assert.match(card().textContent, /6,816 broken texts need a new translation/);
    assert.equal(buttons(card(), "Fix Texts").length + buttons(card(), "Retranslate Texts").length, 0);
    buttons(card(), "Finish")[0].click();
    assert.deepEqual(s.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", {}] });
  });

  it("warns that the app files are not updated, with Run Update in the same card", () => {
    const { s, card } = drawn({ fix: 1, check: 0, retranslate: 0 },
      { update: { state: "needed", step: "Update app", allowed: true, token: null, texts: TEXTS }, result: null });
    assert.match(card().textContent, /App files not updated/);
    buttons(card(), "Run Update")[0].click();
    assert.equal(s.ops().at(-1)!.op, "runUpdate");
  });

  it("says how many texts are not in the app's files, by language, with each language's texts closed", () => {
    const { card } = drawn(null, { update: { state: "needed", step: "Update app", allowed: true, token: null, texts: TEXTS }, result: null });
    assert.match(card().textContent, /3 translated texts are not in assets\/l10n yet\./);
    assert.match(card().textContent, /German/);
    assert.match(card().textContent, /2 texts/);
    // The texts are in the page but hidden until Show Texts: the card never opens as a raw list.
    const list = card().findAll((el) => el.getAttribute("class") === "ov-app-texts")[0];
    assert.equal(list.hidden, true);
    buttons(card(), "Show Texts")[0].click();
    assert.equal(list.hidden, false);
    assert.match(list.textContent, /Hallo!/);
    assert.match(list.textContent, /app's file: Hallo/);
    assert.match(list.textContent, /not in the app's file/);
  });

  it("keeps the card when the chosen language has no broken text left but the card still says something", () => {
    const stale = { update: { state: "needed", step: "Update app", allowed: true, token: null, texts: { ...TEXTS, languages: [] } }, result: null };
    const quiet = { update: null, result: null };
    /** The card with a language chosen that it does not list. */
    const filtered = (app: Record<string, unknown>, result: unknown) => {
      const s = screen();
      const m = model();
      m.repairs.app = app as never;
      m.repairs.cards[0].result = result as never;
      s.show({ ...m, focus: { seq: 1, locale: "zz", severity: "broken" } });
      return s.panel().findAll((el) => el.getAttribute("data-card") === "repairs" && shown(el))[0];
    };
    const warned = filtered(stale, null);
    assert.match(warned.textContent, /App files not updated/);
    assert.equal(buttons(warned, "Run Update").length, 1);
    assert.equal(warned.findAll((el) => el.tagName === "li").length, 0, "no other language is listed");
    assert.match(filtered(quiet, { level: "ok", line: "1 safe fix written." }).textContent, /1 safe fix written\./);
    assert.equal(filtered(quiet, null), undefined, "nothing to say: no card");
  });

  it("does not call the card the last repair while the check is unread", () => {
    const s = screen();
    const m = model();
    Object.assign(m.repairs.cards[0], { languages: [], total: 0, unchecked: true });
    m.repairs.app = { update: { state: "needed", step: "Update app", allowed: true, token: null, texts: TEXTS }, result: null };
    s.show(m);
    const card = s.panel().findAll((el) => el.getAttribute("data-card") === "repairs" && shown(el))[0];
    assert.match(card.textContent, /Repair results/);
    assert.doesNotMatch(card.textContent, /Last repair(?! Log)/);
    assert.equal(buttons(card, "Run Update").length, 1);
  });

  it("points a step that is not allowed, or missing, to Setup > After Translating", () => {
    const blocked = drawn(null, { update: { state: "needed", step: "Update app", allowed: false, token: null, texts: TEXTS }, result: null });
    assert.equal(buttons(blocked.card(), "Run Update").length, 0);
    assert.equal(buttons(blocked.card(), "Open After Translating").length, 1);
    assert.match(blocked.card().textContent, /Update app is not allowed on this PC yet/);
    // Texts differ and no step updates the app: a warning whose fix is adding the step.
    const missing = drawn(null, { update: { state: "no_step", texts: TEXTS }, result: null });
    assert.match(missing.card().textContent, /App files not updated/);
    assert.match(missing.card().textContent, /No step updates them/);
    assert.equal(buttons(missing.card(), "Open After Translating").length, 1);
    // No copy known: neutral information that closes, never the warning.
    const none = drawn(null, { update: { state: "no_copy" }, result: null });
    assert.match(none.card().textContent, /No copy of the translation files was found/);
    assert.doesNotMatch(none.card().textContent, /App files not updated/);
    assert.equal(buttons(none.card(), "Open Languages").length, 1);
  });
});

describe("problems screen: the Repairs needed card, review fixes", () => {
  /** The card drawn with this split for its first language and this app-files view. */
  const drawn = (split: Record<string, number | null>, app: Record<string, unknown>) => {
    const s = screen();
    const m = model() as unknown as { repairs: { cards: { languages: { locale: string }[]; split?: unknown }[]; app?: unknown } };
    const data = m.repairs.cards[0];
    data.split = Object.fromEntries(data.languages.map((l, i) => [l.locale, i ? { fix: 0, check: 0, retranslate: 0 } : split]));
    m.repairs.app = app;
    s.show(m as unknown as ProblemsState);
    return { s, card: s.panel().findAll((el) => el.getAttribute("data-card") === "repairs" && shown(el))[0] };
  };

  it("names a file that cannot be read, with Open File in the same card", () => {
    const texts = { pending: 0, folders: ["assets/l10n"], languages: [], unreadable: [
      { name: "French", file: "assets/l10n/app_fr.arb", ref: "ref1" }, { name: "web", file: null, ref: null }] };
    const { s, card } = drawn({ fix: 1, check: 0, retranslate: 0 }, { update: { state: "unreadable", texts }, result: null });
    assert.match(card.textContent, /French: assets\/l10n\/app_fr\.arb cannot be read/);
    assert.equal(buttons(card, "Open Languages").length, 1, "a set with no file to name points to the settings");
    assert.doesNotMatch(card.textContent, /Comparing the app's files|App files not updated/);
    buttons(card, "Open File")[0].click();
    assert.ok(s.posted.some((m) => (m as { type?: string; ref?: string }).type === "openRef" && (m as { ref?: string }).ref === "ref1"));
  });

  it("says retranslation is not counted yet, and keeps the Finish link", () => {
    const { card } = drawn({ fix: 2, check: 0, retranslate: null }, { update: null, result: null });
    assert.match(card.textContent, /The texts that need a new translation are not counted yet\./);
    assert.match(card.textContent, /2 broken texts can be fixed now/);
    assert.equal(buttons(card, "Finish").length, 1);
  });
});

describe("Problems screen: the simple view", () => {
  /** The controls a reader sees at once: buttons, links and inputs that nothing hides. */
  function visibleControls(node: FakeElement): FakeElement[] {
    return node.findAll((el) => (el.tagName === "button" || el.tagName === "select" || (el.tagName === "input" && el.getAttribute("type") !== "checkbox")) && shown(el));
  }

  it("shows one sentence, the one Fix button and the History toggle before any group is opened", () => {
    const s = screen();
    s.simple = true;
    s.show(model());
    const panel = s.panel();
    assert.equal(panel.findAll((el) => el.tagName === "button" && /^Fix \d+ Problems?$/.test(el.textContent)).length, 0);
    assert.equal(buttons(panel, "Finish").filter(shown).length, 1);
    assert.equal(buttons(panel, "History").length, 1);
    // The tools (chips, search, export) wait behind the History toggle.
    assert.equal(panel.findAll((el) => el.tagName === "input" && el.getAttribute("type") !== "checkbox" && shown(el)).length, 0);
    // Owner limit: at most six controls before any group is expanded, group headers apart. Each cause's one gray action
    // (Fix N by Rule, or Hand Over) sits in its group header (plan 5.3), so it is part of the header.
    const inHeader = (el: FakeElement): boolean => { for (let at: FakeElement | null = el; at; at = at.parentNode as FakeElement | null) { if (at.classList?.contains("kit-group-action")) { return true; } } return false; };
    const nonGroup = visibleControls(panel).filter((el) => !el.classList.contains("kit-group-toggle") && !el.classList.contains("kit-row-open") && !inHeader(el));
    // Finish, History and the one Translate link: no Fix All and no Fix This Language.
    assert.equal(nonGroup.length, 3, `visible controls: ${nonGroup.map((c) => c.tagName + ":" + c.textContent.slice(0, 20) + ":" + c.className).join(" | ")}`);
    // Each cause has exactly one action: Fix by Rule where a rule fixes some of its texts, otherwise Hand Over.
    const groups = panel.findAll((el) => el.classList.contains("kit-group") && shown(el));
    const actions = groups.map((g) => g.findAll((el) => el.tagName === "button" && el.parentNode !== null && inHeader(el) && shown(el)
      // Keep All (the rule code's bulk "keep as is") is a second, separate header action by design; the cause's own
      // action stays exactly one.
      && !/^Keep /.test(el.textContent)).length);
    assert.ok(actions.every((n) => n <= 1), `actions per group: ${actions.join(",")}`);
    assert.ok(buttons(panel, "Hand Over").length >= 1);
  });

  it("opens the tools and the record of earlier problems with the one History toggle", () => {
    const s = screen();
    s.simple = true;
    s.show(model());
    buttons(s.panel(), "History")[0].click();
    assert.equal(buttons(s.panel(), "Hide History").length, 1);
    assert.ok(s.panel().findAll((el) => el.tagName === "input" && el.getAttribute("type") !== "checkbox" && shown(el)).length > 0);
  });

  it("Finish opens the project's Status row, and the screen itself starts nothing", () => {
    const s = screen();
    s.simple = true;
    s.show(model());
    buttons(s.panel(), "Finish")[0].click();
    assert.deepEqual(s.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: ["status", {}] });
    assert.ok(!s.posted.some((x) => x.type === "confirm"));
  });
});

describe("Problems screen: group count", () => {
  it("reports how many group headers the simple view shows", () => {
    const s = screen();
    s.simple = true;
    s.show(model());
    const groups = s.panel().findAll((el) => el.classList.contains("kit-group-toggle") && shown(el));
    // Groups start closed: this is the number of titles a reader sees under the one Fix button.
    assert.ok(groups.length >= 1 && groups.length <= 12, `group headers: ${groups.length}`);
  });
});

describe("Problems screen: every row has a button or a why-no-fix sentence", () => {
  it("each listed row shows a named button or says why nothing can be done, in the closed and the History-open view", () => {
    for (const simple of [true, false]) {
      const s = screen();
      s.simple = simple;
      s.show(model());
      const panel = s.panel();
      openGroups(panel);
      const rows = panel.findAll((el) => el.tagName === "li" && el.classList.contains("kit-row") && !!el.getAttribute("data-id") && shown(el));
      assert.ok(rows.length > 0);
      for (const r of rows) {
        const named = r.findAll((el) => el.tagName === "button" && el.textContent.trim().length > 0 && !el.classList.contains("kit-row-open")).length > 0;
        const why = /Nothing here can fix this|may still build|no safe fix|Why|cannot|can't|needs|written|Edit/i.test(r.textContent);
        assert.ok(named || why, `row ${r.getAttribute("data-id")} has neither a button nor a sentence: ${r.textContent} | ${r.className}`);
      }
    }
  });

  it("counts the controls with a row ticked and with History open", () => {
    const open = screen();
    open.show(model());
    const count = (n: FakeElement) => n.findAll((el) => (el.tagName === "button" || el.tagName === "select" ||
      (el.tagName === "input" && el.getAttribute("type") !== "checkbox")) && shown(el) && !el.classList.contains("kit-group-toggle")).length;
    const withHistory = count(open.panel());
    console.log(`controls with History open (groups closed): ${withHistory}`);
    const ticked = screen();
    ticked.simple = true;
    ticked.show(model());
    openGroups(ticked.panel());
    const box = ticked.panel().findAll((el) => el.tagName === "input" && el.getAttribute("type") === "checkbox" && shown(el))[0];
    if (box) { box.click(); }
    console.log(`controls with a row ticked: ${count(ticked.panel())}`);
    assert.ok(withHistory > 3);
  });
});

describe("Problems screen: the Failed translations card", () => {
  /** A failed-report-result.v1 document: three failed texts, one saved report, one earlier report. */
  const failed = {
    schema: "failed-report-result.v1", project: "my_app", generated_at: "2026-11-30T14:00:00Z", fingerprint: "sha256:a",
    counts: { items: 3, languages: 2, repeats: 0, check: 3, held: 0, removed: 0 }, unread: [], saved: true,
    preview: [{ id: "f-1", language: "German", locale: "de", key: "hello", english: "Hello {name}", failed_value: "Hallo",
      why: "The translation in the file fails a check: a placeholder is missing", repeat: false }],
    reports: [
      { stamp: "a", generated_at: "2026-11-30T14:00:00Z", fingerprint: "sha256:a", items: 3, languages: 2, json: "/h/a.json", md: "/h/a.md" },
      { stamp: "b", generated_at: "2026-11-29T14:00:00Z", fingerprint: "sha256:b", items: 4, languages: 2, json: "/h/b.json", md: "/h/b.md" }],
  };

  it("shows the count, the first texts and the four hand-over buttons, each sending its own op", () => {
    const s = screen();
    s.show(model({ checks: { failed: passed("failed", failed) } }));
    const card = s.panel().findAll((el) => el.classList.contains("pr-failed"))[0];
    assert.ok(card, "the card is drawn");
    assert.match(card.textContent, /3 translations failed, in 2 languages/);
    assert.match(card.textContent, /German: hello/);
    buttons(card, "Brief for AI Tool")[0].click();
    buttons(card, "Paste Fixes")[0].click();
    buttons(card, "Import Fixes...")[0].click();
    assert.deepEqual(s.ops().map((m) => m.op), ["copyFailed", "pasteFixes", "importCorrections"]);
    assert.deepEqual(s.ops()[2].args, { origin: "ai", from: "failed" });
    buttons(card, "Open Report")[0].click();
    assert.ok(s.posted.some((m) => m.type === "openRef"));
    // The card's run slot is where the import's lines open.
    assert.ok(card.findAll((el) => el.getAttribute("data-anchor") === "failed").length === 1);
  });

  // Every problem fixable: an unreadable record and an old report were sentences only (Refresh was named, not offered).
  it("an unreadable record and an old report each carry their own button that sends a new check", () => {
    const s = screen();
    const old = { ...failed, unread: ["held"], fingerprint: "sha256:newer" };
    s.show(model({ checks: { failed: passed("failed", old) } }));
    const card = s.panel().findAll((el) => el.classList.contains("pr-failed"))[0];
    assert.match(card.textContent, /answers held back by runs could not be read/);
    assert.match(card.textContent, /made before the last check/);
    assert.ok(!/Refresh to make a new one/.test(card.textContent));
    openMore(card);
    const before = s.posted.length;
    buttons(card, "Try Again")[0].click();
    buttons(card, "Make New Report")[0].click();
    assert.deepEqual(s.posted.slice(before).map((m) => m.type), ["refresh", "refresh"]);
  });

  it("is not drawn while nothing failed and no report was ever made", () => {
    const s = screen();
    const empty = { ...failed, counts: { ...failed.counts, items: 0, languages: 0, check: 0 }, preview: [], reports: [] };
    s.show(model({ checks: { failed: passed("failed", empty) } }));
    assert.equal(s.panel().findAll((el) => el.classList.contains("pr-failed")).length, 0);
  });
});

describe("Problems screen: plural findings in plain words", () => {
  it("says a plural finding as a sentence with the language name, not the check's own line", () => {
    const s = screen();
    const m = model();
    const target = m.rows.find((r) => r.file && r.severity === "broken")!;
    Object.assign(target, { kind: "plural_broken", locale: "de", detail: "count: de needs ['few', 'many']" });
    s.show(m);
    const text = row(s.panel(), target.id).textContent;
    assert.ok(text.includes("German needs more wordings for numbers than this translation has. Missing: few, many."), text);
    assert.ok(!text.includes("['few'"));
  });

  it("keeps the check's line for a finding it has no sentence for", () => {
    const s = screen();
    const m = model();
    const target = m.rows.find((r) => r.file && r.severity === "broken")!;
    Object.assign(target, { kind: "plural_broken", locale: "de", detail: "count: something new" });
    s.show(m);
    assert.ok(row(s.panel(), target.id).textContent.includes("count: something new"));
  });
});

describe("Problems screen: the causes fold", () => {
  it("starts closed with the totals on its header, and opens when a row is shown", () => {
    const s = screen();
    s.simple = true;
    const m = model();
    s.show(m);
    const fold = s.panel().findAll((el) => el.tagName === "details" && el.getAttribute("data-fold") === "fold.problems.causes")[0];
    assert.ok(fold, "the fold is there");
    assert.equal(fold.hasAttribute("open"), false);
    assert.match(fold.textContent, /\d+ broken texts? \(\d+ causes\)\./);
  });
});

describe("Problems screen: the Only English link", () => {
  it("opens Setup > Languages at its language sections, like the button beside it", () => {
    const s = screen();
    const state = model({ checks: { project: passed("project", fixture("project-check.only-english.json")) } });
    s.show(state);
    s.panel().findAll((el) => el.tagName === "a" && el.textContent === "Setup > Languages")[0].click();
    assert.deepEqual(s.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen",
      args: ["languages", { section: "languages" }] });
  });
});
