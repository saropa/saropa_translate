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
import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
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
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "problems")[0];
  return {
    win, posted, panel,
    show(state: ProblemsState | Record<string, unknown>, confirm: unknown = null) {
      version += 1;
      send({ type: "tab", tab: "problems", version, state: { ...state, confirm } });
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
  return node.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el));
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
    assert.ok(text.includes("A value the app fills in, such as a name, was lost or renamed. Use Fix or Edit."));
    // Plan 5.3 (item 11): every group starts closed, a summary row with its count, spread and one gray action.
    assert.equal(rowIds(s.panel()).length, 0);
    const placeholder = s.panel().findAll((el) => el.classList.contains("kit-group") && el.textContent.includes("Placeholder changed"))[0];
    assert.ok(placeholder.textContent.includes("In 2 languages."));
    assert.equal(buttons(placeholder, "Fix 1 by Rule").length, 1);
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

  it("7.11: with only unused texts left the bar offers Remove, not 'No safe fixes here'", () => {
    const s = screen();
    const m = model();
    m.rows = m.rows.filter((r) => r.severity === "unused");
    m.groups = m.groups.filter((g) => g.severity === "unused");
    m.totals = { ...m.totals, broken: 0, warnings: 0, missing: 0 };
    // Nothing broken or doubtful: no guided path, so the block has the one step Remove.
    m.path = null;
    s.show(m);
    const primary = s.panel().findAll((el) => el.tagName === "button" && el.classList.contains("btn-primary") && shown(el));
    assert.deepEqual(primary.map((b) => b.textContent), ["Remove 1 Unused Text"]);
    assert.ok(!s.panel().textContent.includes("No safe fixes here"));
  });

  // Plan 4.7a R-P11, R-P14, R-P15: the primary names "by Rule", leaves the suggestion to check out, says what Fix
  // does before the click, and the texts without a fix are one link away.
  it("has exactly one primary button, Fix by Rule with its count, the line saying what Fix does, and the no-fix link", () => {
    const s = screen();
    s.show(model());
    const primary = s.panel().findAll((el) => el.tagName === "button" && el.classList.contains("btn-primary") && shown(el));
    assert.equal(primary.length, 1);
    assert.equal(primary[0].textContent, "Fix 1 Text by Rule");
    assert.ok(s.panel().textContent.includes("Fix edits the text by fixed rules. It does not translate again."));
    primary[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "fix", args: { ids: ["p-d68b22b2b420118f"], from: "block" } });
    // The link filters the list to the broken texts without a fix, each saying why.
    const link = s.panel().findAll((el) => el.tagName === "button" && /^Show \d+ Without a Fix$/.test(el.textContent) && shown(el))[0];
    assert.ok(link, "the no-fix link is shown");
    link.click();
    openGroups(s.panel());
    const ids = rowIds(s.panel());
    assert.ok(ids.length > 0 && ids.includes("p-07a8a3536d3d47fe") && !ids.includes("p-d68b22b2b420118f"));
    assert.ok(row(s.panel(), "p-07a8a3536d3d47fe").textContent.includes("The place for the missing part is not certain."));
  });

  it("a suggestion to check says what to check and offers Accept, Edit and Reject, never Fix", () => {
    const s = screen();
    s.show(model());
    openGroups(s.panel());
    const r = row(s.panel(), "p-7690cf30b2fb2895");
    assert.ok(r.textContent.includes("Check that each plural form has the right word for its numbers."));
    assert.ok(!r.textContent.includes("Read before writing"));
    assert.equal(buttons(r, "Fix").length, 0);
    buttons(r, "Accept")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "accept", args: { ids: ["p-7690cf30b2fb2895"], row: "p-7690cf30b2fb2895" } });
    buttons(r, "Reject")[0].click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "reject", args: { id: "p-7690cf30b2fb2895" } });
    assert.equal(buttons(r, "Edit").length, 1);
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

  // Plan 4.7b requirement 1: the totals reconcile. One line per kind in its own unit, chips with the same names, a
  // note on how texts are counted, no grand total; a chosen chip is said in the list header, never in the totals.
  it("totals: one line per kind in its unit, chips named the same, the counting note, and the list header", () => {
    const s = screen();
    const m = model();
    // A text with two warning kinds: the warning groups add up to more than the warning total.
    m.groups = m.groups.map((g) => (g.id === "warning:english_left" ? { ...g, count: g.count + 1 } : g));
    m.groups.push({ id: "warning:plural_held", severity: "warning", kind: "plural_held", count: 2 });
    s.show(m);
    const totals = s.panel().findAll((el) => el.classList.contains("pr-totals"))[0];
    const text = totals.textContent;
    // The broken texts are said once, by the block above; the totals list the other kinds.
    assert.ok(!text.includes("broken texts must be fixed"));
    assert.ok(text.includes("4 texts may be wrong; not required, check them after the broken ones"));
    assert.ok(text.includes("48 texts are not translated"));
    assert.ok(text.includes("1 English text is used nowhere in the code"));
    assert.ok(text.includes("2 texts are skipped by translation runs; listed with May Be Wrong, not counted in it"));
    assert.ok(text.includes("Each text in each language is counted once, under its worst problem."));
    const chips = s.panel().findAll((el) => el.classList.contains("kit-chip")).map((el) => el.textContent);
    assert.ok(["Must Fix", "May Be Wrong", "Not Translated", "Unused"].every((name) => chips.some((c) => c.startsWith(name))));
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("May Be Wrong"))[0].click();
    const head = s.panel().findAll((el) => el.classList.contains("pr-list-head"))[0].textContent;
    // Item 16: "Not required; check them after the broken ones" is said once, by the totals line, not again here.
    // The pressed chip already says the kind and its count; the header does not say them again.
    assert.ok(!head.includes("Showing:"));
    assert.ok(!head.includes("Not required"));
    assert.ok(head.includes("Some texts have more than one problem, so the groups add up to more than 4."));
    // The totals do not change with the chip.
    assert.equal(s.panel().findAll((el) => el.classList.contains("pr-totals"))[0].textContent, text);
    // Translate These on the missing line opens the Translate tab; nothing runs.
    buttons(totals, "Translate These")[0].click();
    assert.deepEqual(s.posted.filter((x) => x.type === "command").pop(), { type: "command", command: "saropaTranslate.openScreen", args: "translate" });
  });

  it("the known problems link shows them, then offers to hide them again", () => {
    const s = screen();
    s.show(model());
    buttons(s.panel(), "Show 1 Hidden Known Problem")[0].click();
    openGroups(s.panel());
    assert.ok(rowIds(s.panel()).includes("p-2de8a0a9b0ded8bb"));
    assert.equal(buttons(s.panel(), "Hide 1 Known Problem Again").length, 1);
  });

  it("a focus request selects the row, filters to its language and says when the row is gone", () => {
    const s = screen();
    const m = model();
    s.show({ ...m, focus: { problemId: "p-07a8a3536d3d47fe", locale: "de", seq: 1 } });
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.classList.contains("is-selected"));
    assert.ok(s.panel().textContent.includes("German"));
    assert.ok(!rowIds(s.panel()).includes("p-49665fd5d8e4caa7"), "French rows are filtered out");
    // The selection's actions show in the bar, gray: the block's step button stays the tab's one primary.
    assert.ok(s.panel().textContent.includes("1 selected"));
    const primary = s.panel().findAll((el) => el.tagName === "button" && el.classList.contains("btn-primary") && shown(el));
    assert.deepEqual(primary.map((b) => b.textContent), ["Fix 1 Text by Rule"]);
    assert.equal(buttons(s.panel(), "Mark 1 as Fine").length, 1);
    // The same sequence number is not applied twice; a new one for a fixed row says so.
    s.show({ ...m, focus: { problemId: "p-gone", seq: 2 } });
    assert.ok(s.panel().textContent.includes("That problem is not on the list any more."));
  });
});

describe("Problems screen: row actions", () => {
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
    assert.deepEqual(s.ops().pop()!.args, { id: "p-07a8a3536d3d47fe", value: "Hallo {name}" });
  });

  it("It's Fine asks why from a list with a default, then sends the reason", () => {
    const s = screen();
    s.show(model());
    buttons(row(s.panel(), "p-07a8a3536d3d47fe"), "It's Fine")[0].click();
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("Why is it fine?"));
    const radios = r.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "radio");
    assert.equal(radios.length, 4);
    radios[1].checked = true;
    radios[1].dispatch("change");
    buttons(r, "Mark as Fine")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { ids: ["p-07a8a3536d3d47fe"], reason: "name" });
  });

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
    const b = buttons(s.panel(), "Remove 2 Bad Translations")[0];
    assert.ok(s.panel().textContent.includes("2 of 4,200 saved translations, kept for reuse, fail the checks."));
    b.click();
    assert.equal(s.ops().pop()!.op, "forgetBad");
  });
});

/** The tab's critical block, or undefined. */
function block(node: FakeElement): FakeElement | undefined {
  return node.findAll((el) => el.classList.contains("pr-block"))[0];
}

/** The shown primary buttons' labels. */
function primaries(node: FakeElement): string[] {
  return blueButtons(node).filter(shown).map((b) => b.textContent);
}

// Plan 4.7b requirements 2 and 5, 5.7: the broken state is one block first, with one marker, steps that add up, one
// blue button, a walk-through, and the out-of-date window's Reload Window as the only blue button (item 28).
describe("Problems screen: guided path and critical block", () => {
  it("states the broken texts with steps that add up, progress, what is left after this step, and one primary", () => {
    const s = screen();
    s.show(model());
    const b = block(s.panel())!;
    assert.ok(b, "the block is drawn");
    const text = b.textContent;
    assert.ok(text.includes("9 broken texts must be fixed"));
    assert.ok(text.includes("0 of 9 fixed · 9 left"));
    // Steps 1 to 3 with 1 + 1 + 7 = 9 texts; the current one says Now, the others offer a gray Start.
    const steps = b.findAll((el) => el.classList.contains("pr-step")).map((el) => el.textContent);
    assert.equal(steps.length, 3);
    assert.ok(steps[0].startsWith("1Fix by rule (no checking needed)1") && steps[0].includes("Now"));
    assert.ok(steps[1].includes("Check suggested plural words") && steps[1].includes("Start Step 2"));
    assert.ok(steps[2].includes("Write the rest by hand7") && steps[2].includes("Start Step 3"));
    assert.ok(text.includes("After step 1: 8 left (1 to check, 7 by hand)."));
    // One marker: the block's edge and one error icon; no "Problem" pill in it.
    assert.ok(b.classList.contains("level-problem"));
    assert.equal(b.findAll((el) => el.classList.contains("codicon-error")).length, 1);
    assert.ok(!text.includes("Problem"));
    assert.deepEqual(primaries(s.panel()), ["Fix 1 Text by Rule"]);
  });

  it("step 2 opens a walk-through with Accept (blue), Edit and Reject; Accept sends every row of the text", () => {
    const s = screen();
    s.show(model());
    const steps = block(s.panel())!.findAll((el) => el.classList.contains("pr-step"));
    buttons(steps[1], "Start Step 2")[0].click();
    const b = block(s.panel())!;
    assert.ok(b.textContent.includes("Check suggested plural words: 1 of 1"));
    assert.ok(b.textContent.includes("step 1 of 3 · 0 of 9 fixed · 9 left"));
    const accept = buttons(b, "Accept")[0];
    assert.ok(accept && !accept.classList.contains("btn-secondary"), "Accept is the blue action of the walk-through");
    assert.equal(buttons(b, "Edit").length, 1);
    assert.equal(buttons(b, "Reject").length, 1);
    // The text shown in the block is not listed twice.
    openGroups(s.panel());
    assert.ok(!rowIds(s.panel()).includes("p-7690cf30b2fb2895"));
    accept.click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "accept", args: { ids: ["p-7690cf30b2fb2895"], row: "p-7690cf30b2fb2895" } });
    // Close goes back to the steps.
    buttons(b, "Back to Steps")[0].click();
    assert.ok(block(s.panel())!.textContent.includes("After step 1"));
  });

  // Review fix (style guide 7.14): while a walk-through was open, every line whose card had left the screen went to the
  // top block, also a row clicked in the list below that the walk never showed. Only the walk's own rows go there now.
  it("with a walk-through open, a line from a row the walk never showed goes to the action bar, not the block", () => {
    const s = screen();
    const m = model();
    s.show(m);
    buttons(block(s.panel())!.findAll((el) => el.classList.contains("pr-step"))[1], "Start Step 2")[0].click();
    assert.ok(block(s.panel())!.textContent.includes("Check suggested plural words: 1 of 1"), "the walk is open");
    s.show({ ...m, undos: [{ id: "undo-1", tone: "ok", text: "Text written. A backup is kept.", subject: "b in German", anchor: "row:left-the-list" }] });
    const bar = s.panel().findAll((el) => el.classList.contains("run-slot") && el.dataset.anchor === "actions")[0];
    assert.ok(bar.textContent.includes("Text written"), "the line is under the action bar");
    assert.ok(!block(s.panel())!.textContent.includes("Text written"), "the block holds only the walk's own lines");
  });

  // Review fix (second round): every row the walk had shown counted as the walk's for the whole walk, so after Next a
  // click on an earlier row, back in the list, put its line in the top block. Where the last click came from decides.
  it("a row clicked in the walk keeps its line in the block; clicked again from the list, the line goes under the list", () => {
    const s = screen();
    const m = model();
    s.show(m);
    buttons(block(s.panel())!.findAll((el) => el.classList.contains("pr-step"))[2], "Start Step 3")[0].click();
    // It's Fine acts on its click; Edit would leave a form open, which keeps the row's card on screen.
    const fine = buttons(block(s.panel())!, "It's Fine")[0];
    const id = fine.dataset.row!;
    // A text marked fine leaves the list; its line has no card of its own any more.
    const written = (): ProblemsState => ({ ...m, rows: m.rows.filter((r) => r.id !== id),
      undos: [{ id: "undo-1", tone: "ok", text: "Text written. A backup is kept.", subject: "a text", anchor: `row:${id}` }] });
    const bar = () => s.panel().findAll((el) => el.classList.contains("run-slot") && el.dataset.anchor === "actions")[0];
    fine.click();
    s.show(written());
    assert.ok(block(s.panel())!.textContent.includes("Text written"), "a click from the walk keeps its line in the block");
    // The same row, clicked from the list after Next took the walk on.
    s.show(m);
    buttons(block(s.panel())!, "Next")[0].click();
    // The earlier row, back in the list: its card opened, as a reader does, then one of its buttons. Open in Code
    // leaves no bar or form open (those keep the card on screen in this fake page); any row button counts as a click.
    const inList = buttons(row(s.panel(), id), "Open in Code")[0];
    assert.ok(inList, "the earlier row is back in the list");
    inList.click();
    // The card is closed again, so the row leaves the list with the next state (an open card stays on screen).
    const li = s.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === id)[0];
    li.findAll((el) => el.classList.contains("kit-row-open") && el.getAttribute("aria-expanded") === "true").forEach((el) => el.click());
    s.show(written());
    assert.ok(bar().textContent.includes("Text written"), "the line goes under the action bar");
    assert.ok(!block(s.panel())!.textContent.includes("Text written"), "not into the block");
  });

  it("step 3 walks the texts without a fix one at a time with Why, Edit (blue) and It's Fine", () => {
    const s = screen();
    s.show(model());
    const steps = block(s.panel())!.findAll((el) => el.classList.contains("pr-step"));
    buttons(steps[2], "Start Step 3")[0].click();
    let b = block(s.panel())!;
    assert.ok(b.textContent.includes("Write the rest by hand: 1 of 7"));
    assert.ok(b.textContent.includes("Why"));
    const edit = buttons(b, "Edit")[0];
    assert.ok(edit && !edit.classList.contains("btn-secondary"), "Edit leads on step 3");
    assert.equal(buttons(b, "It's Fine").length, 1);
    buttons(b, "Next")[0].click();
    b = block(s.panel())!;
    assert.ok(b.textContent.includes("Write the rest by hand: 2 of 7"));
    // Edit opens its field inside the block.
    buttons(b, "Edit")[0].click();
    assert.equal(block(s.panel())!.findAll((el) => el.tagName === "textarea").length, 1);
  });

  it("Show as List ticks the step's rows, so the bulk bar names the number", () => {
    const s = screen();
    s.show(model());
    buttons(block(s.panel())!.findAll((el) => el.classList.contains("pr-step"))[1], "Start Step 2")[0].click();
    buttons(block(s.panel())!, "Show as List")[0].click();
    openGroups(s.panel());
    assert.deepEqual(rowIds(s.panel()), ["p-7690cf30b2fb2895"]);
    assert.ok(s.panel().textContent.includes("Step: Check suggested plural words"));
    assert.equal(buttons(s.panel(), "Accept 1 Ticked").length, 1);
  });

  it("another chip shrinks the block to one line with its button; the list header does not repeat the chip", () => {
    const s = screen();
    s.show(model());
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("May Be Wrong"))[0].click();
    const b = block(s.panel())!;
    assert.ok(b.textContent.includes("9 broken texts must be fixed · step 1 of 3 · 0 of 9 fixed · 9 left"));
    assert.equal(b.findAll((el) => el.classList.contains("pr-step")).length, 0);
    assert.deepEqual(primaries(s.panel()), ["Fix 1 Text by Rule"]);
    assert.ok(!s.panel().findAll((el) => el.classList.contains("pr-list-head"))[0].textContent.includes("Showing:"));
  });

  it("nothing broken: the warnings path in the warning level, with its own steps", () => {
    const s = screen();
    const m = model();
    m.path = { level: "warning", total: 4, done: 1, left: 3, unlisted: 0,
      steps: [{ id: "english_left", texts: 2, ids: ["p-395ab343889d3764", "p-ffe803dc4b73baca"] }, { id: "other", texts: 1, ids: ["p-7c6d50e865d1bab9"] }] };
    s.show(m);
    const b = block(s.panel())!;
    assert.ok(b.classList.contains("level-attention"));
    assert.ok(b.textContent.includes("Nothing is broken. 3 texts may be wrong"));
    assert.ok(b.textContent.includes("1 of 4 checked · 3 left"));
    assert.ok(b.textContent.includes("Other warnings"));
    assert.deepEqual(primaries(s.panel()), ["Check 2 Texts"]);
  });

  it("an out-of-date window: the sentence with Reload Window as the only blue button; Fix and Accept are off with the reason", () => {
    const s = screen();
    const m = model();
    const sentence = "This window runs Saropa Translate 0.4.2; 0.4.3 is installed.";
    m.outdated = { text: sentence };
    s.show(m);
    const b = block(s.panel())!;
    assert.ok(b.textContent.includes(sentence));
    assert.deepEqual(primaries(s.panel()), ["Reload Window"]);
    buttons(b, "Reload Window")[0].click();
    assert.deepEqual(s.posted.filter((x) => x.type === "command").pop(), { type: "command", command: "workbench.action.reloadWindow" });
    const step = buttons(b, "Fix 1 Text by Rule")[0];
    assert.ok(step.disabled && step.getAttribute("title") === sentence);
    openGroups(s.panel());
    const accept = buttons(row(s.panel(), "p-7690cf30b2fb2895"), "Accept")[0];
    assert.ok(accept.disabled && accept.getAttribute("title") === sentence);
    // With nothing to fix, the sentence still stands alone at the top of the tab.
    s.show({ ...m, status: "success", rows: [], groups: [], path: null });
    assert.ok(s.panel().textContent.includes(sentence));
    assert.deepEqual(primaries(s.panel()), ["Reload Window"]);
  });
});

// Plan 4.7a R-P1 to R-P3, R-P10: a gray Export for AI with its scope, the result line with Open File, the origin
// picker (AI by default) and Import Corrections, the refused rows of an import, and the ticked rows' export.
describe("Problems screen: export for AI", () => {
  it("exports all problems, or the shown ones by default while a filter is on", () => {
    const s = screen();
    s.show(model());
    const exp = buttons(s.panel(), "Export for AI")[0];
    assert.ok(exp && exp.classList.contains("btn-secondary"));
    exp.click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "export", args: {} });
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("May Be Wrong"))[0].click();
    assert.ok(s.panel().textContent.includes("Shown problems") && s.panel().textContent.includes("All problems"));
    buttons(s.panel(), "Export for AI")[0].click();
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

  // Bug: the action bar's run slot moved into the top block, so Export for AI's progress, result and error showed at
  // the top of the screen instead of under the clicked button (style guide 7.14).
  it("the export's progress, errors and import Undo open under the action bar, never in the top block", () => {
    const s = screen();
    s.show({ ...model(), notice: { tone: "bad", text: "Export failure line.", anchor: "actions" },
      undos: [{ id: "undo-9", tone: "ok", text: "Corrections imported: 1.", subject: "German", anchor: "actions" }] });
    const slot = (name: string) => s.panel().findAll((el) => el.classList.contains("run-slot") && el.dataset.anchor === name)[0];
    const block = s.panel().findAll((el) => el.classList.contains("pr-block"))[0];
    assert.ok(!block.textContent.includes("Export failure line.") && !block.textContent.includes("Corrections imported"));
    assert.ok(slot("actions").textContent.includes("Export failure line.") && slot("actions").textContent.includes("Corrections imported"));
    // The slot follows the action bar directly.
    const body = s.panel().findAll((el) => el.classList.contains("pr-body"))[0];
    const children = Array.from(body.children) as unknown[];
    const bar = s.panel().findAll((el) => el.classList.contains("pr-actions-bar"))[0];
    assert.equal(children.indexOf(slot("actions")), children.indexOf(bar) + 1);
    // The block's own buttons keep a slot of their own inside it.
    assert.ok(block.findAll((el) => el.classList.contains("run-slot") && el.dataset.anchor === "block").length === 1);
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
    assert.ok(s.panel().findAll((el) => el.tagName === "button" && /^Mark 1[\d,]+ as Fine$/.test(el.textContent)).length === 1);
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
    assert.ok(text.includes("Translate each language below, then refresh this list to see what is left."));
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
    // Each row is one line: its ID, its English and a small Edit, with no language or badge repeated.
    const first = state.rows.find((r) => r.severity === "missing" && r.locale === locale)!;
    const one = opened[0];
    assert.ok(one.textContent.includes(first.key) && one.textContent.includes(first.english));
    assert.equal(buttons(one, "Edit").length, 1);
    assert.ok(!one.textContent.includes("Not translated yet"));
    buttons(missingLine(s.panel(), locale), "Show 50 More")[0].click();
    assert.equal(missingRows(missingLine(s.panel(), locale)).filter(shown).length, 100);
    // Edit opens the inline field in that row.
    buttons(one, "Edit")[0].click();
    assert.ok(s.panel().findAll((el) => el.classList.contains("pr-edit-input")).length === 1);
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

  it("Allow This Difference opens a bar with the catalog name, its (i) and a reason box, and sends the reason", () => {
    const s = screen();
    s.show(withSettings());
    buttons(row(s.panel(), "p-07a8a3536d3d47fe"), "Allow This Difference")[0].click();
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("Allowed differences in length"));
    assert.ok(r.textContent.includes("until you save it to the project"));
    // The (i) button opens the catalog's explanation inline and says so to a screen reader.
    const info = r.findAll((el) => el.tagName === "button" && el.classList.contains("set-info"))[0];
    assert.equal(info.getAttribute("aria-expanded"), "false");
    info.click();
    assert.equal(info.getAttribute("aria-expanded"), "true");
    assert.ok(shown(r.findAll((el) => el.classList.contains("set-about"))[0]));
    const box = r.findAll((el) => el.tagName === "input" && el.classList.contains("pr-bar-input"))[0];
    box.value = "No name in German";
    box.dispatch("input");
    // A state arriving while typing keeps the bar and its text.
    s.show(withSettings());
    const again = row(s.panel(), "p-07a8a3536d3d47fe").findAll((el) => el.tagName === "input" && el.classList.contains("pr-bar-input"))[0];
    assert.equal(again.value, "No name in German");
    buttons(row(s.panel(), "p-07a8a3536d3d47fe"), "Allow This Difference").pop()!.click();
    assert.deepEqual(s.ops().pop(), { type: "op", tab: "problems", op: "allowDiff", args: { id: "p-07a8a3536d3d47fe", reason: "No name in German" } });
  });

  it("a same-as-English row asks for no reason; plain words stand in without the settings check", () => {
    const s = screen();
    s.show(model());
    openGroups(s.panel());
    buttons(row(s.panel(), "p-395ab343889d3764"), "Allow This Difference")[0].click();
    const r = row(s.panel(), "p-395ab343889d3764");
    assert.ok(r.textContent.includes("Allowed to match English"));
    assert.equal(r.findAll((el) => el.classList.contains("pr-bar-input")).length, 0);
    assert.equal(r.findAll((el) => el.classList.contains("set-info")).length, 0);
    buttons(r, "Allow This Difference").pop()!.click();
    assert.deepEqual(s.ops().pop()!.args, { id: "p-395ab343889d3764" });
  });

  it("Add to Glossary from the menu prefills the English and the translation, and sends both", () => {
    const s = screen();
    s.show(withSettings());
    const target = row(s.panel(), "p-07a8a3536d3d47fe");
    target.fire("contextmenu", { clientX: 10, clientY: 10 } as never);
    s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item") && el.textContent === "Add This Text to the Glossary…")[0].click();
    const r = row(s.panel(), "p-07a8a3536d3d47fe");
    assert.ok(r.textContent.includes("This project's glossary, kept by the tool"));
    const boxes = r.findAll((el) => el.tagName === "input" && el.classList.contains("pr-bar-input"));
    assert.deepEqual(boxes.map((b) => b.value), ["Hello {name}", "Hallo"]);
    assert.equal(boxes[1].getAttribute("lang"), "de");
    boxes[0].value = "Hello";
    boxes[0].dispatch("input");
    buttons(r, "Add to Glossary")[0].click();
    assert.deepEqual(s.ops().pop()!.args, { id: "p-07a8a3536d3d47fe", term: "Hello", translation: "Hallo" });
  });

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

describe("Problems screen: doubled plural forms", () => {
  it("draws the files with one button, which only asks; a project never written gets the hand fix instead", () => {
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
    buttons(scr.panel(), "Fix 3 Plural Texts")[0].click();
    assert.equal(scr.ops().at(-1)!.op, "fixPlurals");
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
  /** A row whose first button is Edit (no fix to write or accept), on a closed card. */
  function editFirst(state: ProblemsState) {
    const found = state.rows.find((r) => r.severity === "broken" && !r.repair && r.actions[0] === "edit"
      && !r.actions.includes("handEdit") && !r.actions.includes("retry"));
    assert.ok(found, "the fixture has a broken row whose first button is Edit");
    return found!;
  }

  it("the line's Edit opens the row's card with the field, and a second click keeps it open", () => {
    const scr = screen();
    const state = model();
    const target = editFirst(state);
    scr.show(state);
    openGroups(scr.panel());
    const li = scr.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === target.id)[0];
    const toggle = li.findAll((el) => el.classList.contains("kit-row-open"))[0];
    assert.equal(toggle.getAttribute("aria-expanded"), "false");
    const line = li.findAll((el) => el.classList.contains("kit-row-action"))[0];
    buttons(line, "Edit")[0].click();
    assert.equal(toggle.getAttribute("aria-expanded"), "true");
    assert.equal(li.findAll((el) => el.classList.contains("pr-edit-input") && shown(el)).length, 1);
    // Opening is never a toggle: Edit again leaves the card open with its one field.
    buttons(line, "Edit")[0].click();
    assert.equal(toggle.getAttribute("aria-expanded"), "true");
    assert.equal(li.findAll((el) => el.classList.contains("pr-edit-input") && shown(el)).length, 1);
  });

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

  it("item 1: a suggestion's closed line leads with Read Suggestion; ticking opens its card before Accept", () => {
    const s = screen();
    s.show(model());
    const read = lineAction(s.panel(), "p-7690cf30b2fb2895");
    assert.equal(read.textContent, "Read Suggestion");
    const li = () => s.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === "p-7690cf30b2fb2895")[0];
    assert.ok(!li().textContent.includes("Check that each plural form"), "closed until read");
    read.click();
    assert.ok(li().textContent.includes("Check that each plural form") && buttons(li(), "Accept").length === 1);
    // Show as List ticks the step's rows: every ticked suggestion is drawn open with its before and after.
    const t = screen();
    t.show(model());
    buttons(block(t.panel())!.findAll((el) => el.classList.contains("pr-step"))[1], "Start Step 2")[0].click();
    buttons(block(t.panel())!, "Show as List")[0].click();
    openGroups(t.panel());
    // The row that slid out of the list when the walk-through took it may still be leaving; the drawn one is checked.
    const ticked = t.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === "p-7690cf30b2fb2895"
      && !el.classList.contains("is-leaving"))[0];
    assert.ok(ticked.textContent.includes("Check that each plural form"));
  });

  it("item 2: under the Unused chip the bar offers a gray Remove and no 'No safe fixes here'", () => {
    const s = screen();
    s.show(model());
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Unused"))[0].click();
    const remove = buttons(s.panel(), "Remove 1 Unused Text");
    assert.equal(remove.length, 1);
    assert.ok(remove[0].classList.contains("btn-secondary"));
    assert.ok(!s.panel().textContent.includes("No safe fixes here"));
    assert.deepEqual(primaries(s.panel()), ["Fix 1 Text by Rule"]);
  });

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

  it("item 4: held, code-only or maybe-used rows alone get their own headline, never 'Some texts are unused'", () => {
    const base = model();
    const plain = base.rows.find((r) => r.id === "p-49665fd5d8e4caa7")!;
    const only = (rows: ProblemsState["rows"]): ProblemsState => ({ ...base, rows, groups: [], path: null,
      totals: { ...base.totals, broken: 0, warnings: 0, missing: 0, unused: 0 } });
    // Texts written in code: named, with Open It in Code as the one primary; the card never says "Not translated yet".
    const code = { ...plain, id: "lint-1", kind: "not_in_catalog" as const, severity: "warning" as const, group: "warning:not_in_catalog",
      value: null, repair: null, skip: null, detail: "avoid_hardcoded_strings", actions: ["where" as const],
      where: [{ label: "lib/a.dart:3", ref: "REF-A" }], file: null };
    const s = screen();
    s.show(only([code]));
    let text = s.panel().textContent;
    assert.ok(text.includes("1 text written in code is not in a translation file yet"));
    assert.ok(!text.includes("Some texts are unused") && !text.includes("No safe fixes here"));
    assert.deepEqual(primaries(s.panel()), ["Open It in Code"]);
    buttons(s.panel(), "Open It in Code")[0].click();
    assert.equal((s.posted.filter((x) => x.type === "openRef").pop() as { ref: string }).ref, "REF-A");
    // Item 5 and 14: the line says the kind in plain words (no rule ID); the card has no "Not translated yet".
    s.show({ ...only([code]), groups: [{ id: "warning:not_in_catalog", severity: "warning", kind: "not_in_catalog", count: 1 }] });
    const li = row(s.panel(), "lint-1");
    assert.ok(!li.textContent.includes("Not translated yet"));
    assert.ok(!li.findAll((el) => el.classList.contains("pr-compact-what"))[0].textContent.includes("avoid_hardcoded"));
    // Maybe-used texts alone: neutral, no warning icon and no primary.
    const maybe = base.rows.filter((r) => r.kind === "maybe_used");
    s.show(only(maybe));
    text = s.panel().textContent;
    assert.ok(text.includes("Nothing to fix. Some texts may still be used"));
    assert.deepEqual(primaries(s.panel()), []);
    assert.equal(s.panel().findAll((el) => el.classList.contains("pr-head"))[0].findAll((el) => el.classList.contains("codicon-warning")).length, 0);
  });

  it("item 5 and 7: a compact line says its kind in plain words, and its Fix says what Fix is", () => {
    const s = screen();
    s.show(model());
    openGroups(s.panel());
    const li = s.panel().findAll((el) => el.tagName === "li" && el.getAttribute("data-id") === "p-49665fd5d8e4caa7")[0];
    const what = li.findAll((el) => el.classList.contains("pr-compact-what"))[0].textContent;
    assert.equal(what, "Placeholder changed");
    const fix = lineAction(s.panel(), "p-d68b22b2b420118f");
    assert.equal(fix.textContent, "Fix");
    assert.equal(fix.getAttribute("title"), "Fix by fixed rules. It does not translate again. A backup is kept.");
    assert.match(fix.getAttribute("aria-label") || "", /^Fix by fixed rules/);
  });

  it("item 6 and 15: the walk-through draws every row of the text, and its note names only buttons it has", () => {
    const s = screen();
    const m = model();
    const first = m.rows.find((r) => r.id === "p-49665fd5d8e4caa7")!;
    // A second problem of the same text and language, without It's Fine.
    const second = { ...first, id: "p-second", kind: "markup_broken" as const, group: "broken:markup_broken",
      actions: first.actions.filter((a) => a !== "fine") };
    first.actions = first.actions.filter((a) => a !== "fine");
    m.rows.push(second);
    m.path = { ...m.path!, steps: m.path!.steps.map((st) => (st.id === "hand" ? { ...st, texts: 1, ids: [first.id, second.id] } : st)) };
    s.show(m);
    buttons(block(s.panel())!.findAll((el) => el.classList.contains("pr-step"))[2], "Start Step 3")[0].click();
    const b = block(s.panel())!;
    assert.equal(b.findAll((el) => el.classList.contains("pr-row")).length, 2);
    assert.ok(b.textContent.includes("Edit opens the text to write it again."));
    assert.ok(!b.textContent.includes("It's Fine keeps"));
  });

  it("item 8: an open confirmation grays the block's button; Open Languages to Save is gray beside the block", () => {
    const s = screen();
    s.show(model(), { id: "c1", text: "Remove the German text? A backup is kept.", action: "Remove Translation" });
    assert.deepEqual(primaries(s.panel()), ["Remove Translation"]);
    assert.equal(buttons(block(s.panel())!, "Fix 1 Text by Rule").length, 1);
    const m = model();
    m.notes = { "p-49665fd5d8e4caa7": "Allowed for this text." };
    s.show(m);
    const save = buttons(row(s.panel(), "p-49665fd5d8e4caa7"), "Open Languages to Save")[0];
    assert.ok(save.classList.contains("btn-secondary"));
  });

  it("item 9: a failed check with no earlier list shows the failure alone with Try Again; stale rows keep Fix off", () => {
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
    const fix = buttons(s.panel(), "Fix 1 Text by Rule")[0];
    assert.ok(fix.disabled);
    assert.match(fix.getAttribute("title") || "", /The last check failed/);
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

  it("item 19: bulk buttons count texts, not rows", () => {
    const s = screen();
    const m = model();
    const fix = m.rows.find((r) => r.id === "p-d68b22b2b420118f")!;
    // A second fix by rule of the same text and language: two rows, one text.
    m.rows.push({ ...fix, id: "p-same-text", repair: { ...fix.repair!, id: "r-same" } });
    s.show(m);
    s.panel().findAll((el) => el.classList.contains("kit-chip") && el.textContent.startsWith("Must Fix"))[0].click();
    s.panel().findAll((el) => el.tagName === "button" && /^Select All \d+ in This View$/.test(el.textContent) && shown(el))[0].click();
    // The bulk bar and the group's own action both name one text; neither counts the two rows.
    assert.ok(buttons(s.panel(), "Fix 1 by Rule").length >= 1);
    assert.equal(buttons(s.panel(), "Fix 2 by Rule").length, 0);
  });
});

// W10: the home's per-language Write Safe Fixes and Retranslate live in the Repairs needed card; with one language
// chosen (Fix {n} in Problems on the Translate home), the card lists and repairs that language alone.
describe("problems screen: the Repairs needed card follows the chosen language", () => {
  it("names every language without a choice, and only the chosen one with it", () => {
    const s = screen();
    const m = model();
    const data = (m as unknown as { repairs: { cards: { id: string; languages: { locale: string }[] }[] } }).repairs.cards
      .find((c) => c.id === "repairs")!;
    const card = () => s.panel().findAll((el) => el.getAttribute("data-card") === "repairs" && shown(el))[0];
    const press = () => card().findAll((el) => el.tagName === "button" && shown(el) && el.textContent !== "")
      .filter((b) => !b.classList.contains("tool-btn"))[0].click();
    s.show(m);
    press();
    assert.deepEqual(s.ops().at(-1)!.args, { id: "repairs", act: "fix" });
    const one = data.languages[0].locale;
    s.show({ ...m, focus: { seq: 1, locale: one, severity: "broken" } });
    assert.equal(card().findAll((el) => el.tagName === "li").length, 1, "only the chosen language is listed");
    press();
    assert.deepEqual(s.ops().at(-1)!.args, { id: "repairs", act: "fix", locale: one });
  });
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

  it("shows each count with its own button", () => {
    const { s, card } = drawn({ fix: 235, check: 0, retranslate: 6816 });
    assert.match(card().textContent, /235 broken texts can be fixed now/);
    assert.match(card().textContent, /6,816 broken texts need a new translation/);
    buttons(card(), "Fix Texts")[0].click();
    assert.deepEqual(s.ops().at(-1)!.args, { id: "repairs", act: "fix" });
    const again = drawn({ fix: 235, check: 0, retranslate: 6816 });
    buttons(again.card(), "Retranslate Texts")[0].click();
    assert.deepEqual(again.s.ops().at(-1)!.args, { id: "repairs", act: "retranslate" });
  });

  it("offers no Fix button when no rule can fix anything", () => {
    const { card } = drawn({ fix: 0, check: 0, retranslate: 4 });
    assert.match(card().textContent, /0 broken texts can be fixed now/);
    assert.equal(buttons(card(), "Fix Texts").length, 0);
    assert.equal(buttons(card(), "Retranslate Texts").length, 1);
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

  it("points a step that is not allowed, or missing, to Setup > Languages", () => {
    const blocked = drawn(null, { update: { state: "needed", step: "Update app", allowed: false, token: null, texts: TEXTS }, result: null });
    assert.equal(buttons(blocked.card(), "Run Update").length, 0);
    assert.equal(buttons(blocked.card(), "Open Languages").length, 1);
    assert.match(blocked.card().textContent, /Update app is not allowed on this PC yet/);
    // Texts differ and no step updates the app: a warning whose fix is adding the step.
    const missing = drawn(null, { update: { state: "no_step", texts: TEXTS }, result: null });
    assert.match(missing.card().textContent, /App files not updated/);
    assert.match(missing.card().textContent, /No step updates them/);
    assert.equal(buttons(missing.card(), "Open Languages").length, 1);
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

  it("says retranslation is not counted yet, and keeps its button", () => {
    const { card } = drawn({ fix: 2, check: 0, retranslate: null }, { update: null, result: null });
    assert.match(card.textContent, /The texts that need a new translation are not counted yet\./);
    assert.match(card.textContent, /2 broken texts can be fixed now/);
    assert.equal(buttons(card, "Retranslate Texts").length, 1);
  });
});
