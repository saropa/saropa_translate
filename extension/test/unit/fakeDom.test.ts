/*
 * The fake DOM itself (fakeDom.ts): the two behaviors the screen tests lean on for keyboard focus and for a
 * readable failure.
 *
 * Isolation (repo rule 2): nothing runs; plain objects only.
 */
import * as assert from "node:assert/strict";
import * as util from "util";
import { describe, it } from "node:test";

import { FakeDocument } from "./fakeDom";

/** A tiny page: body > section > button, with a handler, the shape every screen test builds. */
function page() {
  const doc = new FakeDocument();
  const panel = doc.createElement("section");
  const button = doc.createElement("button");
  button.addEventListener("click", () => undefined);
  panel.appendChild(button);
  doc.body.appendChild(panel);
  return { doc, panel, button };
}

describe("fake DOM", () => {
  // Fix: assert's failure message inspects both operands at depth 1000, getters on, custom inspectors off. The
  // back links (parentNode, ownerDocument, listeners) were enumerable, so a failed assert.equal on two
  // elements of a real screen walked the page again through every link and grew past 15 GB without ending.
  // Checked on a three-node page with the assert's own options, so a regression fails here instead of hanging.
  it("keeps the back links out of an inspected element, so a failed assert stays short", () => {
    const { panel, button } = page();
    for (const el of [panel, button]) {
      assert.deepEqual(Object.keys(el).filter((k) => ["parentNode", "ownerDocument", "listeners", "children"].includes(k)), []);
    }
    const shown = util.inspect(panel, { compact: false, customInspect: false, depth: 1000, maxArrayLength: Infinity,
      showHidden: false, showProxy: false, sorted: true, getters: true });
    assert.ok(!shown.includes("ownerDocument") && !shown.includes("parentNode") && !shown.includes("children"), shown);
    // The message names both elements by their summary, and stays a few kilobytes.
    assert.throws(() => assert.equal(panel, button),
      (err: Error) => err.message.length < 20000 && err.message.includes("<section") && err.message.includes("<button"));
  });

  // A browser drops the focus of an element that leaves the page, also when it is only moved; the screens'
  // focus fixes (Review's headline button and Show links) exist because of it, so the fake must do the same.
  it("drops the focus to the body when the focused element is moved or removed", () => {
    const { doc, panel, button } = page();
    button.focus();
    const other = doc.createElement("div");
    doc.body.appendChild(other);
    other.appendChild(button);
    assert.equal(doc.activeElement === doc.body, true);
    button.focus();
    panel.replaceChildren();
    other.replaceChildren();
    assert.equal(doc.activeElement === doc.body, true);
    button.focus();
    assert.equal(doc.activeElement === button, true);
  });

  it("keeps the focus when an unrelated part is redrawn", () => {
    const { doc, panel, button } = page();
    const side = doc.createElement("div");
    doc.body.appendChild(side);
    side.appendChild(doc.createElement("span"));
    button.focus();
    side.replaceChildren();
    assert.equal(doc.activeElement === button, true);
    assert.equal(panel.contains(button), true);
  });
});
