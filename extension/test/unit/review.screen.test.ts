/*
 * Run > Review, the screen side (dashboard/js/screens/tabs/review.js): drawn in the fake DOM from the
 * controller's own view model, so the two halves are tested together. Also draws every screen-state
 * fixture folder (extension/test/fixtures/screens/review/<state>, used for screenshots in fixture mode)
 * and checks that each one draws without a missing string, a failed update or two primary buttons.
 *
 * Isolation (repo rule 2): fixtures only; nothing runs.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult } from "../../src/checks/types";
import { FIXTURE_ENV, loadFixtures } from "../../src/screens/fixtures";
import { RunService, sampleModeText } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { controller } from "../../src/screens/tabs/review";
import * as m from "../../src/screens/tabs/reviewModel";
import { blueButtons, FakeElement, FakeWindow, runScripts, openMore } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const NOW = new Date(2026, 10, 30, 9, 10, 0).getTime();
const FOLDER = "D:\\src\\my_app";
const STATES = path.join(FIXTURES, "screens", "review");
const fixture = (name: string): unknown => JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8"));

/** The kit's and this tab's English catalogs, merged as the extension sends them. */
function strings(): Record<string, string> {
  const read = (f: string) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", f), "utf8"));
  return { ...read("kit.en.json"), ...read("review.en.json") };
}

/** A read-only tab context over fixed check results (the controller's state() needs nothing else). */
function viewOf(checks: Partial<Record<CheckKind, CheckResult>>, memory: Record<string, unknown> = {}, translation = true, dev = false): unknown {
  const ctx: TabContext = {
    t, tab: "review", project: { name: "my_app", folder: FOLDER }, dev, translation, option: () => false,
    check: <T>(kind: CheckKind) => (checks[kind] as CheckResult<T> | undefined) || null,
    requestCheck: () => undefined, run: () => Promise.reject(new Error("no runs in screen tests")),
    askConfirm: () => "c", confirmData: () => null, clicked: false, ref: (f) => `ref:${path.basename(f)}`, refresh: () => undefined,
    memory,
  };
  return controller.state(ctx);
}

const ok = <T>(kind: CheckKind, data: T): CheckResult<T> => ({ kind, at: new Date(NOW - 120000).toISOString(), ok: true, data, lastGood: null });
const READY = {
  prereq: ok("prereq", { state: "ok" }),
  engines: ok("engines", { default: { tag: "qwen3.5:9b" }, models: [{ tag: "qwen3.5:9b", installed: true, installed_size_bytes: 6.6e9 },
    { tag: "qwen3:8b", installed: true, installed_size_bytes: 5.2e9 }] }),
  review: ok("review", { attention: m.parseAttention(fixture("redo-attention.ok.json"))!, levels: m.parseLevels(fixture("levels-list.ok.json")),
    approval: { approved: true, name: "my_app" }, exportFolder: FOLDER } as m.ReviewCheck),
};

/** The Run screen with the Review tab open, after init. */
function load() {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  let uiState: unknown;
  win.acquireVsCodeApi = () => ({ postMessage: (msg: unknown) => { posted.push(JSON.parse(JSON.stringify(msg))); },
    getState: () => uiState, setState: (s: unknown) => { uiState = s; } });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((x) => path.join(DASHBOARD, x[1])));
  (win.SaropaKit as { setNow(f: () => number): void }).setNow(() => NOW);
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  let version = 0;
  /** "init" builds the page; sent again (screenPanel.optionsChanged) it mounts the tab anew. */
  const init = () => { version = 0; send({ type: "init", section: "run", active: "review", dev: false, features: { translation: true }, strings: strings(),
    tabs: [{ id: "translate", label: "Translate", count: null }, { id: "review", label: "Review", count: 5 }, { id: "benchmark", label: "Benchmark", count: null }],
    frame: { project: { name: "my_app", folder: FOLDER }, checkedAt: null, rechecking: null, run: null, tabs: [] } }); };
  init();
  const tab = (state: unknown, confirm: unknown = null) => {
    version += 1;
    send({ type: "tab", tab: "review", version, state: { ...(state as object), confirm } });
  };
  return { win, screen, posted, tab, init, ops: () => posted.filter((p) => p.type === "op") };
}

const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));
const shown = (el: FakeElement) => {
  for (let at: FakeElement | null = el; at; at = at.parentNode) {
    if (at.hidden) { return false; }
  }
  return true;
};
const buttons = (root: FakeElement, label: string) => root.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el));
const primaries = (root: FakeElement) => blueButtons(root);
/** Choose a group in the group picker, as a user's pick would (density limit: the chips became one picker). */
const pickGroup = (root: FakeElement, id: string) => {
  const select = byClass(root, "review-group-select")[0];
  select.value = id;
  select.dispatch("change");
};
/** Open every closed language group (plan 5.3: they all start closed), as a user's clicks would. */
const openGroups = (root: FakeElement) => byClass(root, "kit-group-toggle")
  .filter((b) => b.getAttribute("aria-expanded") !== "true").forEach((b) => b.click());

describe("review screen", () => {
  it("draws the groups in one picker with counts, opens on the largest group, and has one primary button", () => {
    const s = load();
    s.tab(viewOf(READY));
    // Density limit: no chips and no toggle; every group, the empty one too, is an option with its count.
    assert.equal(byClass(s.screen, "kit-chip").length, 0);
    const select = byClass(s.screen, "review-group-select")[0];
    assert.deepEqual(select.findAll((o) => o.tagName === "option").map((o) => o.textContent), ["Held back (1)", "English changed (1)",
      "Made by an old engine (2)", "Redone, not accepted (1)", "Fails a newer check (0)", "Approved (2)", "Locked (1)"]);
    assert.equal(select.value, "old_engine");
    const primary = primaries(s.screen);
    assert.equal(primary.length, 1);
    assert.equal(primary[0].textContent, "Redo 2 Texts");
    assert.ok(s.screen.textContent.includes("4 texts listed"));
    // Rows are built when their language is opened.
    openGroups(s.screen);
    assert.ok(s.screen.textContent.includes("Made by Qwen, version unknown"));
    assert.deepEqual(s.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("there is no Show Empty Groups toggle, and the picker carries no color (plan 4.5, 5.7)", () => {
    const s = load();
    s.tab(viewOf(READY));
    assert.equal(buttons(s.screen, "Show Empty Groups").length, 0);
    assert.equal(buttons(s.screen, "Hide Empty Groups").length, 0);
    assert.ok(!byClass(s.screen, "review-group")[0].classList.contains("kit-framed"));
  });

  // Review is optional: waiting and held texts are plain information, never a warning or a problem.
  it("draws the headline plain with waiting and held texts", () => {
    const s = load();
    s.tab(viewOf(READY));
    const head = byClass(s.screen, "kit-headline")[0];
    assert.ok(head.textContent.includes("A check stopped 1 of them"));
    assert.ok(head.classList.contains("tone-info"));
    assert.ok(!head.classList.contains("tone-warn") && !head.classList.contains("tone-bad"));
  });

  it("the primary sits in the headline and sends from there", () => {
    const s = load();
    s.tab(viewOf(READY));
    const head = byClass(s.screen, "kit-headline")[0];
    assert.equal(primaries(head).length, 1);
    primaries(head)[0].click();
    const op = s.ops().pop()!;
    assert.equal((op.args as { from: string }).from, "head");
  });

  // Plan critical-state table, Review row: "steps by group when groups differ in their fix". Four groups wait in
  // this fixture, so "More tools" lists four steps, the group on screen marked, the others with Show.
  it("lists one step per waiting group in More tools; Show switches the group", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    openMore(s.screen);
    const head = byClass(s.screen, "review-tools")[0];
    assert.equal(byClass(byClass(s.screen, "kit-headline")[0], "review-step").length, 0);
    const steps = byClass(head, "review-step");
    assert.deepEqual(steps.map((li) => li.findAll((e) => e.tagName === "span")[0].textContent), [
      "Held back: Redo 1 Text", "English changed: Redo 1 Text", "Made by an old engine: Redo 2 Texts", "Redone, not accepted: Keep 1 New Text"]);
    assert.equal(steps[2].getAttribute("aria-current"), "step");
    assert.equal(byClass(head, "is-current").length, 1);
    // Still one primary: the step links are text links, not blue buttons.
    assert.equal(primaries(s.screen).length, 1);
    buttons(steps[0], "Show")[0].click();
    assert.equal(byClass(s.screen, "review-group-select")[0].value, "held_back");
    assert.equal(byClass(head, "review-step")[0].getAttribute("aria-current"), "step");
    assert.equal(primaries(s.screen)[0].textContent, "Redo 1 Text");
  });

  it("one waiting group needs no steps list", () => {
    const s = load();
    const v = viewOf(READY) as { chips: { id: string; count: number }[] };
    s.tab({ ...v, chips: v.chips.map((c) => (c.id === "old_engine" || c.id === "approved" || c.id === "locked" ? c : { ...c, count: 0 })) });
    assert.equal(byClass(s.screen, "review-steps").filter(shown).length, 0);
  });

  // Item 9 open point: a new headline (counts changed) took the focus off its kept primary button.
  it("the headline's primary keeps the keyboard focus when the headline is made anew", () => {
    const s = load();
    s.tab(viewOf(READY));
    const primary = primaries(s.screen)[0];
    primary.focus();
    const v = viewOf(READY) as { total: number };
    s.tab({ ...v, total: v.total + 1 });
    assert.equal(s.win.document.activeElement, primary);
  });

  // The fake DOM drops the focus of a moved node as a browser does, so this fails if the rebuilt steps list
  // leaves a keyboard user on the page body instead of the same Show link.
  it("a focused Show link keeps the focus when the counts change", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    openMore(s.screen);
    const link = buttons(byClass(s.screen, "review-step")[0], "Show")[0];
    link.focus();
    const v = viewOf(READY) as { total: number; chips: { id: string; count: number }[] };
    s.tab({ ...v, total: v.total + 1, chips: v.chips.map((c) => (c.id === "held_back" ? { ...c, count: c.count + 1 } : c)) });
    s.win.advance(0);
    assert.equal(buttons(byClass(s.screen, "review-step")[0], "Show")[0], link);
    assert.equal(s.win.document.activeElement, link);
  });

  it("pressing Show moves the focus to that group's fix", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    openMore(s.screen);
    const link = buttons(byClass(s.screen, "review-step")[0], "Show")[0];
    link.focus();
    link.click();
    s.win.advance(0);
    assert.equal(s.win.document.activeElement, primaries(s.screen)[0]);
  });

  it("a Show link whose group stops waiting hands the focus to the primary", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    openMore(s.screen);
    buttons(byClass(s.screen, "review-step")[0], "Show")[0].focus();
    const v = viewOf(READY) as { total: number; chips: { id: string; count: number }[] };
    s.tab({ ...v, total: v.total - 1, chips: v.chips.map((c) => (c.id === "held_back" ? { ...c, count: 0 } : c)) });
    s.win.advance(0);
    assert.equal(s.win.document.activeElement, primaries(s.screen)[0]);
  });

  for (const how of ["answered", "cancelled"]) {
    it(`a question asked from the primary gives the focus back when it is ${how}`, () => {
      const s = load();
      s.tab(viewOf(READY));
      const primary = primaries(s.screen)[0];
      primary.focus();
      primary.click();
      const question = { id: "c1", text: "Redo 2 texts?", action: "Redo Now", anchor: "head" };
      s.tab(viewOf(READY), question);
      s.win.advance(0);
      const bar = byClass(s.screen, "kit-confirm")[0];
      const ok = buttons(bar, "Redo Now")[0];
      assert.equal(s.win.document.activeElement, ok);
      if (how === "cancelled") { buttons(bar, "Cancel")[0].click(); } else { ok.click(); }
      const v = viewOf(READY) as { total: number };
      s.tab({ ...v, total: v.total + 1 });
      s.win.advance(0);
      assert.equal(s.win.document.activeElement, primaries(s.screen)[0]);
    });
  }

  it("a closing question leaves a focus the user moved elsewhere", () => {
    const s = load();
    s.tab(viewOf(READY));
    primaries(s.screen)[0].focus();
    primaries(s.screen)[0].click();
    s.tab(viewOf(READY), { id: "c1", text: "Redo 2 texts?", action: "Redo Now", anchor: "head" });
    s.win.advance(0);
    const refresh = byClass(s.screen, "screen-refresh")[0];
    refresh.focus();
    s.tab(viewOf(READY));
    s.win.advance(0);
    assert.equal(s.win.document.activeElement, refresh);
  });

  // screenPanel.optionsChanged sends "init" again to an open page.
  it("a second init draws one primary and the steps list again", () => {
    const s = load();
    s.tab(viewOf(READY));
    const steps = byClass(s.screen, "review-step").length;
    s.init();
    s.tab(viewOf(READY));
    assert.equal(primaries(s.screen).length, 1);
    assert.equal(byClass(s.screen, "review-step").length, steps);
    assert.equal(primaries(byClass(s.screen, "kit-headline")[0]).length, 1);
    assert.deepEqual(s.win.warnings, []);
  });

  it("a stopped language opens to one line per reason; texts show only inside an opened reason", () => {
    const s = load();
    const v = viewOf(READY) as { rows: { id: string; chips: string[]; locale: string; why?: object }[]; groups: Record<string, unknown> };
    const held = v.rows.find((r) => r.chips.includes("held_back"))!;
    held.why = { held_back: "placeholders" };
    // 60 counted, one sent: the reason's line says 60 and offers the next page.
    v.groups.held_back = [{ locale: held.locale, project: "", count: 60, reasons: [{ code: "placeholders", count: 60 }] }];
    s.tab(v);
    pickGroup(s.screen, "held_back");
    s.win.advance(1000);
    const groups = () => byClass(s.screen, "kit-group");
    assert.equal(groups().length, 2, "the language and its one reason");
    assert.equal(byClass(s.screen, "review-row").length, 0, "nothing built while closed");
    assert.ok(groups()[1].textContent.includes("Placeholders or markup differ from the English"));
    byClass(groups()[0], "kit-group-toggle")[0].click();
    assert.equal(byClass(s.screen, "review-row").length, 0, "the reason is still closed");
    byClass(groups()[1], "kit-group-toggle")[0].click();
    assert.equal(byClass(s.screen, "review-row").length, 1);
    // A redraw (refresh, Keep, Redo) keeps both open.
    s.tab(v);
    assert.ok(!groups()[0].classList.contains("is-collapsed"));
    assert.ok(!groups()[1].classList.contains("is-collapsed"));
    buttons(s.screen, "Show 50 More Texts")[0].click();
    const more = s.ops().pop()!;
    assert.equal(more.op, "more");
    assert.equal((more.args as { reason: string }).reason, "placeholders");
    // The reason's Redo names the group, so it covers the texts not sent too.
    buttons(groups()[1], "Redo 60 Texts")[0].click();
    const redo = s.ops().pop()!;
    assert.equal(redo.op, "redo");
    assert.deepEqual([(redo.args as { from: string }).from, (redo.args as { reason: string }).reason], ["group", "placeholders"]);
    // Keeping a whole group cannot be undone, so it is not offered.
    assert.equal(buttons(s.screen, "Keep All").length, 0);
  });

  // Overview's Review Waiting Texts on a language row hands its language over; the picker shows it chosen.
  it("the Language picker offers every listed language by name, shows the chosen one and sends a change", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    const box = byClass(s.screen, "review-language")[0];
    assert.ok(shown(box));
    const select = byClass(box, "review-language-select")[0];
    assert.deepEqual(select.findAll((o) => o.tagName === "option").map((o) => o.textContent),
      ["Every language", "French", "German", "Japanese", "Spanish"]);
    assert.equal(select.value, "");
    s.tab({ ...(viewOf(READY) as object), language: "es" });
    assert.equal(select.value, "es");
    select.value = "ja";
    select.dispatch("change");
    assert.deepEqual(s.ops().pop()!.args, { language: "ja" });
    // One language listed and none chosen: nothing to choose, so no picker.
    s.tab({ ...(viewOf(READY) as object), languages: ["fr"], language: "" });
    assert.equal(shown(box), false);
  });

  it("each closed group shows its own fix, with no tone, pill or status word (plan 4.5, 5.3)", () => {
    const s = load();
    s.tab(viewOf(READY));
    const groups = byClass(s.screen, "kit-group");
    assert.ok(groups.length > 0);
    for (const g of groups) {
      // Closed, uncolored, and its fix sits on the summary row.
      assert.ok(g.classList.contains("is-collapsed"));
      assert.ok(!g.classList.contains("kit-framed"));
      assert.equal(byClass(g, "kit-group-action")[0].textContent.startsWith("Approve "), true);
    }
    // The old-engine group's fix approves exactly that group's texts, answered above the list.
    byClass(groups[0], "kit-group-action")[0].findAll((el) => el.tagName === "button")[0].click();
    const op = s.ops().pop()!;
    assert.equal(op.op, "approve");
    assert.equal((op.args as { from: string }).from, "group");
    // The op names the group; the extension finds its texts.
    assert.ok((op.args as { locale: string }).locale);
    // A held-back group is redone, not approved.
    pickGroup(s.screen, "held_back");
    assert.ok(byClass(s.screen, "kit-group-action").some((a) => a.textContent.startsWith("Redo 1 ")));
    // Rows carry no status of their own.
    assert.equal(byClass(s.screen, "kit-row").filter((r) => r.classList.contains("kit-framed")).length, 0);
  });

  it("an unknown maker says nothing (no Maker not recorded)", () => {
    const s = load();
    const v = viewOf(READY) as { rows: Record<string, unknown>[] };
    s.tab({ ...v, rows: v.rows.map((r) => ({ ...r, madeBy: null })) });
    assert.ok(!s.screen.textContent.includes("not recorded"));
    assert.equal(byClass(s.screen, "review-made").length, 0);
  });

  it("the model is a read-only line with Change Model, and the redo sends no model (UI plan 4.8)", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    const line = byClass(s.screen, "review-model")[0];
    assert.ok(shown(line));
    // No picker: the line holds no select (the Made by and Found in filters keep theirs).
    assert.equal(line.findAll((e) => e.tagName === "select").length, 0);
    assert.match(line.textContent, /Qwen 3\.5 9B, 6\.6 GB/);
    buttons(s.screen, "Change Model")[0].click();
    assert.deepEqual(s.posted.pop(), { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
    primaries(s.screen)[0].click();
    const op = s.ops().pop()!;
    assert.equal(op.op, "redo");
    assert.deepEqual(op.args, { chip: "old_engine", ids: [], from: "head", model: null, oldModel: "", source: "" });
  });

  it("the group picker switches the list, the button and the model line; redone texts show old and new", () => {
    const s = load();
    s.tab(viewOf(READY));
    pickGroup(s.screen, "redone");
    assert.equal(primaries(s.screen)[0].textContent, "Keep 1 New Text");
    assert.ok(!shown(byClass(s.screen, "review-model")[0]));
    openGroups(s.screen);
    const compare = byClass(s.screen, "review-compare");
    assert.equal(compare.length, 1);
    assert.ok(compare[0].textContent.includes("家"));
    assert.ok(compare[0].textContent.includes("ホーム"));
    openGroups(s.screen);
    buttons(s.screen, "Restore Old")[0].click();
    assert.equal(s.ops().pop()!.op, "restore");
    pickGroup(s.screen, "locked");
    assert.equal(primaries(s.screen)[0].textContent, "Unlock 1 Text");
  });

  it("ticking a row names the count and shows the bulk buttons", () => {
    const s = load();
    s.tab(viewOf(READY));
    openGroups(s.screen);
    const box = s.screen.findAll((el) => el.tagName === "input" && el.classList.contains("kit-row-box"))[0];
    box.checked = true;
    box.dispatch("change");
    assert.equal(primaries(s.screen)[0].textContent, "Redo 1 Text");
    assert.equal(buttons(s.screen, "Approve 1 Text").length, 1);
    buttons(s.screen, "Keep 1 Text")[0].click();
    const op = s.ops().pop()!;
    assert.equal(op.op, "keep");
    assert.equal((op.args as { ids: string[] }).ids.length, 1);
  });

  it("Edit opens an editor in the row that warns about a lost placeholder, then saves", () => {
    const s = load();
    s.tab(viewOf(READY));
    pickGroup(s.screen, "held_back");
    // Rows of the old chip slide out first.
    s.win.advance(1000);
    openGroups(s.screen);
    // Density limit: Edit is no inline button; it is in the row's "..." menu and right-click menu.
    assert.equal(buttons(s.screen, "Edit").length, 0);
    const row = byClass(s.screen, "review-row").find((r) => shown(r))!;
    row.fire("contextmenu", { clientX: 5, clientY: 5 } as never);
    s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item") && el.textContent === "Edit This Translation…")[0].click();
    const box = byClass(s.screen, "review-edit-box")[0];
    assert.equal(box.value, "{anzahl} Kontakte");
    const warn = byClass(s.screen, "review-edit-warn")[0];
    assert.ok(shown(warn));
    assert.ok(warn.textContent.includes("{count}"));
    box.value = "{count} Kontakte";
    box.dispatch("input");
    assert.ok(!shown(warn));
    // A state arriving while editing keeps the editor and its text.
    s.tab(viewOf(READY));
    assert.equal(byClass(s.screen, "review-edit-box")[0].value, "{count} Kontakte");
    buttons(s.screen, "Save Text")[0].click();
    const op = s.ops().pop()!;
    assert.equal(op.op, "edit");
    assert.equal((op.args as { value: string }).value, "{count} Kontakte");
  });

  it("the confirmation bar, the approval line and a notice with its file", () => {
    const s = load();
    const notApproved = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck), approval: { approved: false, name: "my_app" } }) };
    s.tab(viewOf(notApproved, { notice: { tone: "ok", text: "Saved 3 texts.", ref: "tok1", refLabel: "Open File" } }),
      { id: "c9", text: "Redo 3 texts in German with Qwen 3, 8B?", action: "Redo 3 Texts" });
    assert.ok(shown(byClass(s.screen, "kit-approval")[0]));
    buttons(s.screen, "Allow Changes")[0].click();
    assert.equal(s.ops().pop()!.op, "approveProject");
    buttons(s.screen, "Open File")[0].click();
    assert.deepEqual(s.posted.pop(), { type: "openRef", ref: "tok1" });
    const bar = byClass(s.screen, "kit-confirm")[0];
    assert.ok(bar.textContent.includes("Redo 3 texts in German"));
    s.win.advance(0);
    buttons(bar, "Redo 3 Texts")[0].click();
    assert.deepEqual(s.posted.pop(), { type: "confirm", tab: "review", confirmId: "c9" });
  });

  it("an open question hides, demotes and disables none of the tab's other buttons", () => {
    const labels = (node: FakeElement): string[] => node.findAll((el) => el.tagName === "button" && shown(el)).map((b) => b.textContent);
    const plain = load();
    plain.tab(viewOf(READY));
    const asking = load();
    asking.tab(viewOf(READY), { id: "c9", text: "Redo 3 texts in German with Qwen 3, 8B?", action: "Redo 3 Texts" });
    const before = labels(plain.screen);
    const during = labels(asking.screen);
    for (const label of before) {
      assert.ok(during.includes(label), `"${label}" vanished while a question was open`);
    }
    assert.ok(primaries(asking.screen).length >= primaries(plain.screen).length, "no primary was demoted");
  });

  it("the unreadable newer checks carry their own Check Again button, not a sentence telling to press Refresh", () => {
    const s = load();
    s.tab(viewOf(READY));
    const line = byClass(s.screen, "review-stricter-unknown")[0];
    assert.ok(line.textContent.includes("The newer checks could not be read"));
    assert.ok(!/Press Refresh/.test(line.textContent), "no instruction a button can do");
    const retry = line.findAll((el) => el.tagName === "button" && el.textContent === "Check Again")[0];
    assert.ok(retry, "Check Again sits in the same line");
    retry.click();
    assert.deepEqual(s.posted.pop(), { type: "refresh" });
  });

  it("not checked yet shows skeleton rows; not available says why and how to fix it", () => {
    const s = load();
    s.tab(viewOf({ prereq: READY.prereq }));
    assert.ok(byClass(s.screen, "kit-skel").length > 0);
    s.tab(viewOf({ prereq: ok("prereq", { state: "no_folder" }) }));
    assert.ok(s.screen.textContent.includes("No folder is open"));
    buttons(s.screen, "Open Folder")[0].click();
    assert.deepEqual(s.posted.pop(), { type: "command", command: "vscode.openFolder" });
  });

  it("nothing waiting says so and offers no action", () => {
    const s = load();
    const empty = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck), attention: m.parseAttention(fixture("redo-attention.empty.json"))! }) };
    s.tab(viewOf(empty));
    assert.ok(s.screen.textContent.includes("No texts listed"));
    // The Approved chip is shown so earlier decisions can be looked at and undone, but nothing is a to-do.
    assert.equal(primaries(s.screen).length, 0);
    assert.equal(buttons(s.screen, "Lock 2 Texts").length, 1);
  });
});

describe("review screen: labels name their object", () => {
  it("a row's menu says what each entry acts on, and an inline button says what it does", () => {
    const s = load();
    s.tab(viewOf(READY));
    openGroups(s.screen);
    const holder = byClass(s.screen, "review-row").find((r) => shown(r))!;
    holder.fire("contextmenu", { clientX: 5, clientY: 5 } as never);
    const items = s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item")).map((el) => el.textContent);
    assert.ok(items.includes("Approve This Translation"), items.join());
    // Keep is an inline button of this row, so the menu does not list it a second time.
    assert.ok(!items.includes("Keep This Translation"), items.join());
    assert.equal(buttons(holder, "Keep")[0].getAttribute("title"), "Leave this translation as it is and take it off this list");
  });

  it("the model and redo filters sit in Redo settings, not in Filter the list", () => {
    const s = load();
    s.tab(viewOf(READY));
    assert.equal(byClass(byClass(s.screen, "review-redo")[0], "review-model-name").length, 1);
    assert.equal(byClass(byClass(s.screen, "review-narrow")[0], "review-model-name").length, 0);
  });

  it("Held back says what to do once in the headline; the group's own sentence is a tip, not a line", () => {
    const s = load();
    s.tab(viewOf(READY));
    pickGroup(s.screen, "held_back");
    const tip = byClass(s.screen, "review-chip-hint")[0];
    // An icon with a tooltip: no paragraph of text under the picker.
    assert.equal(tip.tagName, "span");
    assert.equal(tip.getAttribute("title"), strings()["review.hint.held_back"]);
    assert.equal(tip.getAttribute("aria-label"), strings()["review.hint.held_back"]);
    assert.ok(!s.screen.textContent.includes(strings()["review.hint.held_back"]));
  });
});

describe("review screen-state fixtures", () => {
  const states = fs.readdirSync(STATES);

  it("covers the seven states plus the review-specific ones", () => {
    for (const name of ["not-checked", "unavailable", "attention", "rechecking", "running", "success", "failed", "large", "not-approved"]) {
      assert.ok(states.includes(name), `missing fixture state ${name}`);
    }
  });

  for (const name of states) {
    it(`${name} draws cleanly`, () => {
      const dir = path.join(STATES, name);
      const fx = loadFixtures({ [FIXTURE_ENV]: dir }, (f) => (fs.existsSync(f) ? fs.readFileSync(f, "utf8") : null), new Date(NOW))!;
      const s = load();
      s.tab(viewOf(Object.fromEntries(fx.checks)));
      assert.deepEqual(s.win.warnings, []);
      assert.ok(primaries(s.screen).length <= 1);
    });
  }
});

describe("review screen: projects picker and restore", () => {
  // Gap 18: the Projects picker is offered to everyone, inside the Filter fold (the six-control density limit).
  it("the picker is drawn without the developer option, inside the Filter fold", () => {
    const s = load();
    s.tab(viewOf(READY));
    openMore(s.screen);
    assert.ok(shown(byClass(s.screen, "review-scope")[0]));
  });

  it("the picker defaults to this project and sends the choice", () => {
    const s = load();
    s.tab(viewOf(READY, {}, true, true));
    const pick = byClass(s.screen, "review-scope-select")[0];
    assert.equal(pick.value, "this");
    pick.value = "every";
    pick.dispatch("change");
    const op = s.ops().pop()!;
    assert.deepEqual([op.op, op.args], ["scope", { scope: "every" }]);
    assert.ok(!shown(byClass(s.screen, "review-restore")[0]));
  });

  it("restore shows the preview with one button naming the count", () => {
    const s = load();
    const state = viewOf(READY) as Record<string, unknown>;
    s.tab({ ...state, restore: { runs: [{ run: "r1", savedAt: new Date(NOW).toISOString(), files: "app_de.arb" }], run: "r1",
      loading: false, refused: null, error: null, items: [{ id: "i1", key: "save", locale: "de", status: "ready", current: "x", before: "y" }] } });
    openMore(s.screen);
    assert.ok(s.screen.textContent.includes("Restore From Backup"));
    buttons(s.screen, "Restore 1 Text")[0].click();
    const op = s.ops().pop()!;
    assert.deepEqual([op.op, op.args], ["restoreBackup", { ids: [], includeProtected: false }]);
    assert.equal(primaries(s.screen).length, 1);
    assert.deepEqual(s.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });
});

describe("review screen: a failed backup preview", () => {
  it("is asked for again when the user opens the section, not on a redraw", () => {
    const s = load();
    const state = { ...(viewOf(READY) as Record<string, unknown>), restore: { runs: [{ run: "r1", savedAt: new Date(NOW).toISOString(),
      files: "app_de.arb" }], run: "r1", loading: false, refused: null, error: "Another run is under way", items: null } };
    s.tab(state);
    const asked = () => s.ops().filter((o) => o.op === "restoreOpen").length;
    s.tab(state);
    assert.equal(asked(), 0);
    // The backup section is a part of the one "More tools" fold: opening that fold asks.
    byClass(s.screen, "review-tools")[0].findAll((el) => el.tagName === "summary")[0].click();
    assert.equal(asked(), 1);
  });
});

describe("review screen: no warning without its fix (style guide 7.11)", () => {
  const RUN = { run: "r1", savedAt: new Date(NOW).toISOString(), files: "app_de.arb" };
  const levelsIn = (root: FakeElement, level: string) => root.findAll((el) => el.classList.contains("kit-status") && el.classList.contains("level-" + level));

  it("a failed backup read offers Read Backup Again, which asks for the same backup", () => {
    const s = load();
    s.tab({ ...(viewOf(READY) as Record<string, unknown>), restore: { runs: [RUN], run: "r1", loading: false, refused: null,
      error: "Another run is under way", items: null } });
    openMore(s.screen);
    const before = s.ops().filter((o) => o.op === "restoreOpen").length;
    buttons(s.screen, "Read Backup Again")[0].click();
    const asked = s.ops().filter((o) => o.op === "restoreOpen");
    assert.equal(asked.length, before + 1);
    assert.deepEqual(asked.pop()!.args, { run: "r1" });
  });

  it("no backup text is a warning: putting one back is a choice", () => {
    const s = load();
    const item = (id: string, status: string) => ({ id, key: id, locale: "de", status, current: "x", before: "y" });
    s.tab({ ...(viewOf(READY) as Record<string, unknown>), restore: { runs: [RUN], run: "r1", loading: false, refused: null, error: null,
      items: [item("a", "changed"), item("b", "gone"), item("c", "bad_backup"), item("d", "protected"), item("e", "ready")] } });
    const list = byClass(s.screen, "review-restore-list")[0];
    // Every one is a gray fact: no red problem, no yellow warning.
    assert.equal(levelsIn(list, "neutral").length, 5);
    assert.equal(levelsIn(list, "problem").length, 0);
    assert.equal(levelsIn(list, "attention").length, 0);
  });

  it("a refused restore says where Allow Changes is", () => {
    const s = load();
    s.tab({ ...(viewOf(READY) as Record<string, unknown>), restore: { runs: [RUN], run: "r1", loading: false,
      refused: "not approved", error: null, items: [{ id: "i1", key: "k", locale: "de", status: "ready", current: "x", before: "y" }] } });
    // The refusal line carries its fix: Allow Changes in the card, or the sentence saying where it is.
    const card = byClass(s.screen, "review-restore-status")[0];
    assert.ok(card.textContent.includes("nothing can be put back"));
    const button = card.findAll((el) => el.tagName === "button" && el.textContent === "Allow Changes").length;
    assert.ok(button === 1 || card.textContent.includes("Use Allow Changes at the top of this tab first."));
  });

  it("a refused restore on a project that blocks changes offers Allow Changes in the restore card (plan 6)", () => {
    const s = load();
    const notApproved = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck), approval: { approved: false, name: "my_app" } }) };
    s.tab({ ...(viewOf(notApproved) as Record<string, unknown>), restore: { runs: [RUN], run: "r1", loading: false,
      refused: "not approved", error: null, items: [{ id: "i1", key: "k", locale: "de", status: "ready", current: "x", before: "y" }] } });
    const card = byClass(s.screen, "review-restore-status")[0];
    // The section is closed, so the button is looked for in the card itself rather than on screen.
    assert.equal(card.findAll((el) => el.tagName === "button" && el.textContent === "Allow Changes").length, 1);
  });

  // Fix (owner report): the read-only project drew "not allowed yet" with an Allow Changes that could never work.
  it("a read-only project says it is never changed and draws no Allow Changes anywhere", () => {
    const s = load();
    const readOnly = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck),
      approval: { approved: false, name: "my_app", protected: true } }) };
    s.tab({ ...(viewOf(readOnly) as Record<string, unknown>), restore: { runs: [RUN], run: "r1", loading: false,
      refused: "protected", error: null, items: [{ id: "i1", key: "k", locale: "de", status: "ready", current: "x", before: "y" }] } });
    assert.equal(s.screen.findAll((el) => el.tagName === "button" && el.textContent === "Allow Changes").length, 0);
    assert.ok(byClass(s.screen, "kit-approval")[0].textContent.includes("Saropa Translate never changes this project."));
    assert.ok(!s.screen.textContent.includes("Open a language to see why, or redo them."));
    assert.ok(!s.screen.textContent.includes("not allowed yet"));
    // The closed "More tools" header carries no warning mark for a refusal nothing can clear.
    assert.equal(levelsIn(byClass(s.screen, "review-tab")[0], "attention").length, 0);
    // No action that writes the project is offered; Keep writes only the tool's journal and stays.
    openGroups(s.screen);
    for (const label of ["Redo", "Lock", "Approve", "Restore Old", "Import Corrections..."]) {
      assert.equal(s.screen.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el)).length, 0, label);
    }
    assert.ok(buttons(s.screen, "Keep").length > 0);
  });

  /** The fixtures of a read-only project: not approved, and the tool says it never writes it. */
  const READ_ONLY = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck),
    approval: { approved: false, name: "my_app", protected: true },
    // One text whose English changed and is not marked yet, so "mark changed" would be offered on a writable project.
    levels: (() => { const levels = m.parseLevels(fixture("levels-list.ok.json"))!;
      return { ...levels, strings: levels.strings.map((s, i) => i ? s : { ...s, sourceChanged: true, level: "translated" }) }; })() }) };

  it("on a read-only project ticked rows offer only Keep, and no step list or mark-changed button shows", () => {
    // The writable twin first: it shows that the list and the button being absent is the read-only rule at work.
    const writable = load();
    writable.tab({ ...(viewOf(READ_ONLY) as Record<string, unknown>), readOnly: false, approved: true });
    /** The "mark changed" button, found by its words whether it is hidden or not. */
    const mark = (root: FakeElement) => root.findAll((el) => el.tagName === "button" && /^Mark \d+ Changed/.test(el.textContent))[0];
    assert.ok(!byClass(writable.screen, "review-steps-section")[0].hidden);
    assert.ok(!mark(writable.screen).hidden);
    const s = load();
    s.tab(viewOf(READ_ONLY));
    assert.ok(byClass(s.screen, "review-steps-section")[0].hidden, "steps");
    assert.ok(mark(s.screen).hidden, "mark changed");
    for (const group of ["held_back", "english_changed", "old_engine"]) {
      pickGroup(s.screen, group);
      s.win.advance(1000);
      openGroups(s.screen);
      const box = s.screen.findAll((el) => el.tagName === "input" && el.classList.contains("kit-row-box") && shown(el))[0];
      box.checked = true;
      box.dispatch("change");
      const bulk = byClass(s.screen, "review-bulk")[0];
      assert.deepEqual(bulk.findAll((el) => el.tagName === "button").map((b) => b.textContent), ["Keep 1 Text"], group);
      box.checked = false;
      box.dispatch("change");
    }
  });

  it("on a read-only project Keep New stays offered, and the group tip names no hidden action", () => {
    const s = load();
    s.tab(viewOf(READ_ONLY));
    pickGroup(s.screen, "redone");
    s.win.advance(1000);
    assert.equal(primaries(s.screen)[0].textContent, "Keep 1 New Text");
    primaries(s.screen)[0].click();
    assert.equal(s.ops().pop()!.op, "keepNew");
    for (const group of ["held_back", "english_changed", "old_engine", "redone", "approved", "locked"]) {
      pickGroup(s.screen, group);
      const tip = byClass(s.screen, "review-chip-hint")[0].getAttribute("title")!;
      assert.ok(tip.length > 0 && !/Redo them|edit them|put the old|Locking|Unlock/.test(tip), group + ": " + tip);
    }
  });

  it("on a read-only project the language group's Keep New button keeps that language's redone texts", () => {
    const s = load();
    s.tab(viewOf(READ_ONLY));
    pickGroup(s.screen, "redone");
    s.win.advance(1000);
    const fix = s.screen.findAll((el) => el.tagName === "button" && /^Keep 1 New .+ Text$/.test(el.textContent) && shown(el));
    assert.equal(fix.length, 1);
    fix[0].click();
    const sent = s.ops().pop()!;
    assert.deepEqual([sent.op, (sent.args as { from: string }).from], ["keepNew", "group"]);
  });

  it("over every project a read-only open folder does not quiet the other projects' held-back texts", () => {
    const s = load();
    const readOnly = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck),
      approval: { approved: false, name: "my_app", protected: true } }) };
    s.tab({ ...(viewOf(readOnly) as Record<string, unknown>), scope: "every" });
    assert.ok(s.screen.textContent.includes("Open a language to see why, or redo them."));
  });

  it("a failed earlier-redos read offers Read Redos Again, and an undecided redo is gray", () => {
    const s = load();
    const past = { runs: [], run: "", decision: "", loading: false, error: "Could not read", entries: null };
    s.tab({ ...(viewOf(READY) as Record<string, unknown>), past });
    openMore(s.screen);
    const before = s.ops().filter((o) => o.op === "pastOpen").length;
    buttons(s.screen, "Read Redos Again")[0].click();
    assert.equal(s.ops().filter((o) => o.op === "pastOpen").length, before + 1);
    s.tab({ ...(viewOf(READY) as Record<string, unknown>), past: { ...past, error: null,
      entries: [{ locale: "de", key: "k", oldValue: "a", newValue: "b", decision: "pending" }] } });
    const list = byClass(s.screen, "review-restore-list").find((l) => l.textContent.includes("Not decided"))!;
    assert.equal(levelsIn(list, "attention").length, 0);
    assert.equal(levelsIn(list, "neutral").length, 1);
  });
});

describe("review screen: Add to Glossary (settings UI plan 4.5)", () => {
  it("the row menu opens a bar prefilled with the English and the translation, with the catalog (i), and sends both", () => {
    const s = load();
    const view = fixture("settings.ok.json");
    s.tab(viewOf({ ...READY, settings: ok("settings", { view, history: null, projects: null }) }));
    openGroups(s.screen);
    const holder = byClass(s.screen, "review-row").find((r) => shown(r))!;
    holder.fire("contextmenu", { clientX: 5, clientY: 5 } as never);
    s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item") && el.textContent === "Add This Text to the Glossary…")[0].click();
    const bar = byClass(s.screen, "review-bar")[0];
    assert.ok(bar.textContent.includes("This project's glossary, kept by the tool"));
    assert.ok(bar.textContent.includes("until it is saved to the project"));
    const info = bar.findAll((el) => el.classList.contains("set-info"))[0];
    info.click();
    assert.equal(info.getAttribute("aria-expanded"), "true");
    const boxes = bar.findAll((el) => el.tagName === "input");
    assert.equal(boxes.length, 2);
    const english = boxes[0].value;
    assert.ok(english.length > 0);
    boxes[1].value = "Neu";
    boxes[1].dispatch("input");
    // A state arriving while typing keeps the bar and its text.
    s.tab(viewOf({ ...READY, settings: ok("settings", { view, history: null, projects: null }) }));
    assert.equal(byClass(s.screen, "review-bar")[0].findAll((el) => el.tagName === "input")[1].value, "Neu");
    buttons(byClass(s.screen, "review-bar")[0], "Add to Glossary")[0].click();
    const op = s.ops().pop()!;
    assert.equal(op.op, "glossary");
    assert.deepEqual({ ...(op.args as object), id: undefined }, { id: undefined, term: english, translation: "Neu" });
  });

  it("a green line stands in the row after it went through, and the bar closes", () => {
    const s = load();
    const v = viewOf(READY) as { rows: { id: string; chips: string[] }[]; defaultChip: string };
    // A row of the chip the tab opens on, so the line is on screen.
    const id = v.rows.find((r) => r.chips.includes(v.defaultChip))!.id;
    s.tab({ ...v, notes: { [id]: "Added to the glossary. Not saved to the project yet." } });
    openGroups(s.screen);
    const note = byClass(s.screen, "review-note").find((n) => shown(n))!;
    assert.ok(note.textContent.includes("Added to the glossary."));
    assert.ok(note.classList.contains("level-ok"));
    // Every string the bar names is in the catalog.
    const catalog = strings();
    for (const key of ["review.row.glossary", "review.bar.copy", "review.glossary.title", "review.glossary.term",
      "review.glossary.translation", "review.glossary.save"]) {
      assert.ok(catalog[key], key);
    }
  });
});

/**
 * Density limit (owner ruling): at most six controls in the default state, one main button, and nothing
 * removed: every item that left the default state is still reachable behind a labelled fold or an (i) tip.
 */
describe("review screen: density limit", () => {
  /**
   * The controls a person can see and press in the tab's default state: buttons, drop-downs, boxes, fold headers
   * and focusable tips. A hidden node and everything in it is skipped; a closed fold shows only its header; the
   * list's own rows (the grouped list) are content, not tab controls, and are counted separately.
   */
  function visibleControls(root: FakeElement, skipList = true): FakeElement[] {
    const found: FakeElement[] = [];
    const walk = (el: FakeElement): void => {
      if (el.hidden) { return; }
      if (skipList && el.classList.contains("kit-list")) { return; }
      const tag = el.tagName;
      const input = tag === "input" && el.getAttribute("type") !== "hidden";
      if (tag === "button" || tag === "select" || tag === "textarea" || tag === "summary" || input || el.getAttribute("tabindex") === "0") {
        found.push(el);
      }
      // A closed fold shows only its header: its body is behind the click.
      const closed = tag === "details" && !el.hasAttribute("open");
      for (const child of el.children) {
        // Text nodes hold no controls.
        if (!(child instanceof FakeElement)) { continue; }
        if (closed && child.tagName !== "summary") { continue; }
        walk(child);
      }
    };
    walk(root);
    return found;
  }
  const tabOf = (s: ReturnType<typeof load>) => byClass(s.screen, "review-tab")[0];
  const withRestoreAndPast = (v: Record<string, unknown>, error = false) => ({ ...v,
    restore: { runs: [{ run: "r1", savedAt: new Date(NOW).toISOString(), files: "app_de.arb" }], run: "r1", loading: false, refused: null,
      error: error ? "Another run is under way" : null, items: error ? null : [{ id: "i1", key: "save", locale: "de", status: "ready", current: "x", before: "y" }] },
    past: { runs: [], run: "", decision: "", loading: false, error: null, entries: [{ locale: "de", key: "k", oldValue: "a", newValue: "b", decision: "kept" }] } });

  it("the default state has at most six controls and one main button, in every group", () => {
    const s = load();
    const view = withRestoreAndPast(viewOf(READY) as Record<string, unknown>);
    s.tab(view);
    for (const id of ["held_back", "english_changed", "old_engine", "redone", "stricter", "approved", "locked"]) {
      pickGroup(s.screen, id);
      s.win.advance(1000);
      const controls = visibleControls(tabOf(s));
      // Counted by name so a failure says which control broke the limit.
      assert.ok(controls.length <= 6, `${id}: ${controls.length} controls: ` + controls.map((c) => c.getAttribute("aria-label") || c.textContent || c.className).join(" | "));
      assert.ok(primaries(s.screen).length <= 1, id);
    }
    // The state named in the audit (two or more groups waiting, several languages): primary, Show in Problems (drawn in
    // the screen's menu), group picker, the group's (i) tip (focusable, so counted), the list's header. More tools is in the menu.
    pickGroup(s.screen, "old_engine");
    assert.equal(visibleControls(tabOf(s)).length, 5);
    assert.equal(primaries(s.screen).length, 1);
  });

  it("with writes not allowed or a failed backup read the default state stays within six", () => {
    const s = load();
    const notApproved = { ...READY, review: ok("review", { ...(READY.review.data as m.ReviewCheck), approval: { approved: false, name: "my_app" } }) };
    s.tab(withRestoreAndPast(viewOf(notApproved) as Record<string, unknown>, true));
    assert.ok(visibleControls(tabOf(s)).length <= 6);
    assert.ok(buttons(s.screen, "Allow Changes").length >= 1);
  });

  it("every group is still listed, with its count, in the picker", () => {
    const s = load();
    const v = viewOf(READY) as { chips: { id: string; count: number }[] };
    s.tab(v);
    const options = byClass(s.screen, "review-group-select")[0].findAll((o) => o.tagName === "option");
    assert.deepEqual(options.map((o) => o.getAttribute("value")).sort(), v.chips.map((c) => c.id).sort());
    for (const c of v.chips) {
      assert.ok(options.some((o) => o.getAttribute("value") === c.id && o.textContent.endsWith(`(${c.count})`)), c.id);
    }
  });

  it("every group's one-line explanation is still there, as the (i) tip", () => {
    const s = load();
    s.tab(viewOf(READY));
    const catalog = strings();
    for (const id of ["held_back", "english_changed", "old_engine", "redone", "stricter", "approved", "locked"]) {
      pickGroup(s.screen, id);
      const tip = byClass(s.screen, "review-chip-hint")[0];
      assert.equal(tip.getAttribute("title"), catalog["review.hint." + id], id);
      assert.equal(tip.getAttribute("aria-label"), catalog["review.hint." + id], id);
    }
  });

  it("the Language picker and the filters moved into the closed Filter fold, which says what is inside", () => {
    const s = load();
    s.tab(viewOf(READY));
    const fold = byClass(s.screen, "review-narrow")[0];
    assert.equal(fold.hasAttribute("open"), false);
    assert.ok(byClass(fold, "review-language-select").length === 1);
    assert.ok(byClass(fold, "review-narrow-since").length === 1);
    assert.ok(byClass(fold, "review-narrow-select").length === 1);
    assert.ok(byClass(fold, "kit-fold-note")[0].textContent.length > 0);
    // Not in the default state: the picker is behind the fold.
    assert.ok(!visibleControls(tabOf(s)).some((c) => c.classList.contains("review-language-select")));
    // With nothing chosen the fold waits inside "More tools".
    const inTools = () => byClass(byClass(s.screen, "review-tools")[0], "review-narrow").length;
    assert.equal(inTools(), 1);
    // A chosen language brings its header out above the list, so a narrowed list is never mistaken for the whole
    // list, and "More tools" stays closed: opening it put 20 controls on the page.
    s.tab({ ...(viewOf(READY) as object), language: "es" });
    assert.equal(inTools(), 0);
    assert.ok(shown(byClass(s.screen, "review-narrow")[0]));
    assert.equal(byClass(s.screen, "review-tools")[0].hasAttribute("open"), false);
    // Cleared again, it goes back.
    s.tab(viewOf(READY));
    assert.equal(inTools(), 1);
  });

  it("steps, redo options, import and export, backups and earlier redos moved into one closed More tools fold", () => {
    const s = load();
    s.tab(withRestoreAndPast(viewOf(READY) as Record<string, unknown>));
    const tools = byClass(s.screen, "review-tools")[0];
    assert.equal(tools.hasAttribute("open"), false);
    const closedNames = visibleControls(tabOf(s)).map((c) => c.textContent);
    openMore(s.screen);
    const inside = (cls: string) => assert.equal(byClass(tools, cls).filter(shown).length, 1, cls);
    inside("review-steps-section");
    inside("review-redo");
    inside("review-actions-section");
    inside("review-restore");
    inside("review-past");
    // The model line, the Change Model button and the file buttons are in there, not on the page.
    assert.equal(buttons(tools, "Change Model").length, 1);
    assert.equal(buttons(tools, "Import Corrections...").length, 1);
    assert.equal(buttons(tools, "Export for a Translator").length, 1);
    assert.equal(buttons(tools, "Restore 1 Text").length, 1);
    // The header names every part on offer, so a closed fold says what is inside.
    const note = byClass(tools, "kit-fold-note")[0].textContent;
    const catalog = strings();
    for (const key of ["review.steps.label", "review.redo_options.title", "review.more.title", "review.restore.title", "review.past.title"]) {
      assert.ok(note.includes(catalog[key]), `${key} missing from "${note}"`);
    }
    // None of those buttons is a visible control in the default state.
    const names = closedNames;
    for (const label of ["Change Model", "Import Corrections...", "Export for a Translator", "Restore 1 Text"]) {
      assert.ok(!names.includes(label), label);
    }
  });

  it("a failed backup read marks the screen's menu, and its fix is in the part the menu opens", () => {
    const s = load();
    s.tab(withRestoreAndPast(viewOf(READY) as Record<string, unknown>, true));
    const tools = byClass(s.screen, "review-tools")[0];
    assert.equal(tools.hasAttribute("open"), false);
    assert.equal(tools.hidden, true, "closed, it is not on the page");
    const menu = byClass(s.screen, "screen-menu")[0];
    assert.equal(byClass(menu, "screen-menu-mark")[0].hidden, false);
    assert.match(menu.getAttribute("aria-label")!, /needs attention/);
    menu.click();
    const item = s.win.document.body.findAll((e) => e.classList.contains("kit-menu-item") && e.textContent === strings()["review.restore.title"])[0];
    assert.ok(item, "the backups are named in the menu");
    item.click();
    assert.equal(tools.hidden, false);
    assert.equal(tools.hasAttribute("open"), true);
    assert.equal(buttons(tools, "Read Backup Again").length, 1);
  });

  it("the screen's menu holds the button that is not critical and presses it", () => {
    const s = load();
    s.tab(viewOf(READY));
    byClass(s.screen, "screen-menu")[0].click();
    const items = s.win.document.body.findAll((e) => e.classList.contains("kit-menu-item"));
    assert.equal(items[0].textContent, "Show in Problems");
    items[0].click();
    assert.deepEqual(s.posted.pop(), { type: "command", command: "saropaTranslate.openScreen", args: "problems" });
  });

  it("Edit is in the row's menu, with Keep and Redo inline", () => {
    const s = load();
    s.tab(viewOf(READY));
    openGroups(s.screen);
    const holder = byClass(s.screen, "review-row").find((r) => shown(r))!;
    assert.equal(buttons(holder, "Edit").length, 0);
    assert.equal(buttons(holder, "Keep").length + buttons(holder, "Redo").length, 2);
    holder.fire("contextmenu", { clientX: 5, clientY: 5 } as never);
    const items = s.win.document.body.findAll((el) => el.classList.contains("kit-menu-item")).map((el) => el.textContent);
    assert.ok(items.includes("Edit This Translation…"), items.join());
  });

  // UI rule 7.11: the sample-data notice carries its fix. No setting or command leaves the mode (the environment
  // variable is read at editor start), so the fix is one plain sentence saying what to do and where.
  it("the sample-data refusal says what to do and names the variable", () => {
    const text = sampleModeText(t);
    assert.ok(text.includes(FIXTURE_ENV), text);
    assert.match(text, /Close the window and open the editor again/);
    // The run service refuses a start in sample mode with exactly this sentence, which the Review notice shows.
    const svc = new RunService({ t, disabled: () => true } as never);
    return svc.start({ tab: "review", label: "Redo", script: "translate", args: [] } as never).then((out) => {
      assert.equal(out.reason, "disabled");
      assert.equal(out.summary, text);
    });
  });
});
