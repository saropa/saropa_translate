/*
 * The shared collapsible section (dashboard/js/screens/kit.js fold and groupedList foldId), the "fold"
 * message that keeps the user's choice, and the Setup model list's closed groups.
 *
 * Isolation (repo rule 2): only repository files are read; everything runs in the fake DOM.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { parseFromScreen } from "../../src/screens/protocol";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

interface Fold {
  node: FakeElement;
  isOpen(): boolean;
  reveal(): void;
  defaultOpen(open: boolean): void;
}

interface Kit {
  setFolds(initial: Record<string, boolean>, save: (id: string, open: boolean) => void): void;
  fold(spec: Record<string, unknown>): Fold;
}

/** The kit alone in a fake window, with the choices it hands to the extension recorded. */
function load(initial: Record<string, boolean> = {}) {
  const win = new FakeWindow();
  runScripts(win, ["i18n.js", "screens/kit.js"].map((f) => path.join(DASHBOARD, "js", f)));
  const kit = win.SaropaKit as unknown as Kit;
  const saved: [string, boolean][] = [];
  kit.setFolds(initial, (id, open) => saved.push([id, open]));
  return { kit, saved };
}

/** A user's click (or Enter or Space, which the browser turns into one) on the header. */
const press = (f: Fold) => f.node.findAll((el) => el.tagName === "summary")[0].click();

describe("shared collapsible section", () => {
  it("starts closed, uses the native summary and remembers only what the user did", () => {
    const { kit, saved } = load();
    const first = kit.fold({ id: "a", title: "Section" });
    assert.equal(first.node.tagName, "details");
    assert.equal(first.isOpen(), false);
    first.reveal();
    assert.deepEqual(saved, [], "opening by code is not a choice");
    press(first);
    press(first);
    assert.deepEqual(saved, [["a", false], ["a", true]]);
    // A rebuilt section (a redraw or a recheck) comes back as the user left it.
    assert.equal(kit.fold({ id: "a", title: "Section" }).isOpen(), true);
  });

  it("a stored choice beats the default, now and when the default changes", () => {
    const { kit } = load({ a: false });
    const section = kit.fold({ id: "a", open: true });
    assert.equal(section.isOpen(), false);
    section.defaultOpen(true);
    assert.equal(section.isOpen(), false);
  });

  it("the header carries the count and the status, so a closed warning shows", () => {
    const { kit } = load();
    const section = kit.fold({ id: "a", title: "Engines", count: 2, level: "problem" });
    assert.ok(section.node.classList.contains("level-problem"));
    const head = section.node.findAll((el) => el.tagName === "summary")[0];
    assert.ok(head.textContent.includes("Engines") && head.textContent.includes("2"));
  });

  it("the extension accepts only a bounded id and a boolean", () => {
    assert.deepEqual(parseFromScreen({ type: "fold", id: "settings.pc", open: true }), { type: "fold", id: "settings.pc", open: true });
    assert.equal(parseFromScreen({ type: "fold", id: "", open: true }), null);
    assert.equal(parseFromScreen({ type: "fold", id: "x".repeat(201), open: true }), null);
    assert.equal(parseFromScreen({ type: "fold", id: "a", open: "yes" }), null);
  });
});
