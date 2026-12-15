/*
 * Problems: language files that cannot be read (owner bug report, contacts' app_bn.arb left with git conflict markers).
 * The check lists them in `broken_files`; the tab draws one card per file with its fix in the same card (style guide 7.11):
 * a conflict shows its preview and Resolve Conflict (one click, backup, Undo), other invalid JSON says there is no
 * automatic fix. Controller side: the state, the one click, the run it makes and the Undo it offers. Screen side: the
 * card's words, that every undecided text is in the page with both versions, and that the button posts its token.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { resolveConflictKey } from "../../src/causes";
import { BrokenFile, ProjectCheck } from "../../src/checks/types";
import { controller } from "../../src/screens/tabs/problems";
import { ProblemsState } from "../../src/screens/tabs/problemsModel";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { fixture, passed, rig } from "./problemsFixtures";

const FILE = "lib/l10n/app_bn.arb";
// Fix: a Resolve Conflict one-click key carries the language ahead of the file (resolveConflictKey), so the tests
// must ask for that key; the old bare "resolveConflict:<file>" was never handed out and the click assertion failed.
const KEY = resolveConflictKey(FILE, "bn");

/** A project check with the contacts case: Bengali left with conflict markers, German with a grammar error. */
function checkWithBroken(): ProjectCheck {
  const check = fixture<ProjectCheck>("project-check.ok.json");
  const conflict: BrokenFile = { resource: "app", path: FILE, locale: "bn", name: "Bengali", kind: "conflict", line: 26724, column: null, blocks: 3, detail: "d",
    resolve: { blocks: 3, decided: 5, needs_person_count: 2, truncated: false, refused: null,
      needs_person: [{ key: "alpha", reason: "tie", chosen: "ours", ours: "OURS-A", theirs: "THEIRS-A", english: "Alpha", line: 26724 },
        { key: "beta", reason: "neither", chosen: "ours", ours: "OURS-B", theirs: "THEIRS-B", english: "Beta", line: 26880 }] } };
  const json: BrokenFile = { resource: "app", path: "lib/l10n/app_de.arb", locale: "de", name: "German", kind: "invalid_json", line: 3, column: 7, blocks: 0, detail: "d",
    resolve: null };
  return { ...check, broken_files: [conflict, json] };
}

describe("Problems: broken files (controller)", () => {
  it("lists each broken file with its token only where a fix can run", () => {
    const s = rig({ checks: { project: passed("project", checkWithBroken()) } });
    const view = s.state();
    assert.equal(view.status, "attention");
    assert.deepEqual(view.brokenFiles!.map((f) => [f.file, f.kind, !!f.token]), [[FILE, "conflict", true], ["lib/l10n/app_de.arb", "invalid_json", false]]);
    assert.equal(view.brokenFiles![0].needsPerson.length, 2);
  });

  it("the click runs resolve_conflict for that file only, once, and offers one Undo for its backup", async () => {
    const s = rig({ checks: { project: passed("project", checkWithBroken()) },
      outcome: () => ({ json: { schema: "resolve-conflict.v1", file: FILE, locale: "bn", applied: true, written: true, blocks: 3,
        decided: [1, 2, 3, 4, 5], needs_person: [1, 2], refused: null, backup_run: "resolve-conflict-1" } }) });
    s.state();
    // The host works out where the click's line opens (controller.anchor) before it redeems the token.
    (s.ctx as { anchor?: string }).anchor = controller.anchor!("oneClick", KEY, s.ctx) ?? undefined;
    await s.clickOneClick(KEY);
    assert.equal(s.runs.length, 1);
    assert.deepEqual(s.runs[0].args.slice(0, 5), ["resolve_conflict", "my_app", "--file", FILE, "--apply"]);
    // The file changed: the project is checked again.
    assert.ok(s.requested.includes("project"));
    const undo = s.state().undos!;
    assert.equal(undo.length, 1);
    assert.equal(undo[0].anchor, `broken:${FILE}`);
    assert.match(undo[0].text, /Resolved 3 conflicts in lib\/l10n\/app_bn\.arb\. 2 texts need a person/);
    assert.match(undo[0].text, /finish or abort the git merge, then stage the file/);
  });

  it("a refusal says why in the card and writes nothing to undo", async () => {
    const s = rig({ checks: { project: passed("project", checkWithBroken()) },
      outcome: () => ({ ok: false, code: 1, json: { schema: "resolve-conflict.v1", file: FILE, locale: "bn", applied: true, written: false, blocks: 0,
        decided: [], needs_person: [], refused: "Nothing was changed: the merged file would still not be valid JSON", backup_run: null } }) });
    s.state();
    (s.ctx as { anchor?: string }).anchor = controller.anchor!("oneClick", KEY, s.ctx) ?? undefined;
    await s.clickOneClick(KEY);
    const view = s.state();
    assert.equal((view.undos || []).length, 0);
    assert.match(view.notice!.text, /would still not be valid JSON/);
    assert.match(view.notice!.text, /Resolve the conflict by hand/);
    assert.equal(view.notice!.anchor, `broken:${FILE}`);
  });
});

/** A loaded screen and the helpers this file needs (the same rig as problems.screen.test.ts). */
function screen() {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const dir = path.join(DASHBOARD, "strings");
  const strings = Object.assign({}, ...fs.readdirSync(dir).filter((f) => f.endsWith(".en.json"))
    .map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"))));
  win.emit("message", JSON.parse(JSON.stringify({ type: "init", section: "audit", active: "problems", dev: false, features: { translation: true, options: {} },
    strings, tabs: [{ id: "problems", label: "Problems", count: 9 }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } })));
  return { win, posted, panel: () => root.findAll((el: FakeElement) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "problems")[0],
    show: (state: ProblemsState) => win.emit("message", JSON.parse(JSON.stringify({ type: "tab", tab: "problems", version: 1, state: { ...state, confirm: null } }))) };
}

describe("Problems: broken files (screen)", () => {
  it("a conflict card says what and where, shows both versions of every undecided text and has the Resolve Conflict button", () => {
    const state = rig({ checks: { project: passed("project", checkWithBroken()) } }).state();
    const s = screen();
    s.show(JSON.parse(JSON.stringify(state)));
    const text = s.panel().textContent;
    assert.match(text, /Translation files that cannot be read/);
    assert.match(text, /Bengali cannot be read: its translation file still holds 3 unresolved git merge conflicts, the first at line 26,724/);
    assert.match(text, /After the fix: finish or abort the git merge, then stage the file/);
    // Information is never hidden: both versions of each undecided text are in the page (inside a section).
    for (const word of ["alpha", "OURS-A", "THEIRS-A", "beta", "OURS-B", "THEIRS-B", "English: Alpha"]) {
      assert.ok(text.includes(word), word);
    }
    const button = s.panel().findAll((el: FakeElement) => el.tagName === "button" && el.textContent === "Resolve Conflict")[0];
    assert.ok(button, "the fix is in the same card");
    button.click();
    assert.ok(s.posted.some((m) => m.type === "confirm" && String(m.confirmId).startsWith("tok:resolveConflict:")));
  });

  it("other invalid JSON says where, that there is no automatic fix, and offers no Resolve Conflict for it", () => {
    const check = checkWithBroken();
    check.broken_files = [check.broken_files![1]];
    const s = screen();
    s.show(JSON.parse(JSON.stringify(rig({ checks: { project: passed("project", check) } }).state())));
    const text = s.panel().textContent;
    assert.match(text, /German cannot be read: its translation file is not valid JSON at line 3, column 7/);
    // The card's fix sentence (problems.broken.json_fix) says the check reruns on save, so no "check again" step is asked of the person.
    assert.match(text, /There is no automatic fix\. Correct that place by hand; the check runs again when the file is saved\./);
    assert.equal(s.panel().findAll((el: FakeElement) => el.tagName === "button" && el.textContent === "Resolve Conflict").length, 0);
    assert.equal(s.panel().findAll((el: FakeElement) => el.tagName === "button" && el.textContent === "Open File").length, 1);
  });
});
