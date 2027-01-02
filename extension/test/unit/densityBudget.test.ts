/*
 * The density budget itself (densityBudget.ts): every screen has one, none passes the ceiling, and the count is honest.
 * The budget is applied to every state the other screen tests draw, from FakeWindow.emit. It runs with the extension's
 * unit suite, which scripts/build.py (test, full) and the package step of scripts/publish.py run before any release.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { BUDGETS, Budget, CEILING, checkDensity, measure } from "./densityBudget";
import { FakeDocument, FakeElement } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** A panel built from a small outline: [tag, class, children]; "open" and "hidden" in the class set those. */
type Outline = [string, string, Outline[]?];
function build(doc: FakeDocument, [tag, cls, kids]: Outline): FakeElement {
  const node = doc.createElement(tag);
  const words = cls.split(" ").filter(Boolean);
  node.setAttribute("class", words.filter((w) => w !== "open" && w !== "hidden").join(" "));
  if (words.includes("open")) { node.setAttribute("open", ""); }
  node.hidden = words.includes("hidden");
  (kids || []).forEach((k) => node.appendChild(build(doc, k)));
  return node;
}
const panel = (...kids: Outline[]) => build(new FakeDocument(), ["div", "", kids]);
const button: Outline = ["button", "btn btn-secondary"];

describe("screen density budget", () => {
  it("every screen has a budget within the ceiling", () => {
    const dir = path.join(DASHBOARD, "js", "screens", "tabs");
    const tabs = fs.readdirSync(dir).flatMap((f) => Array.from(fs.readFileSync(path.join(dir, f), "utf8").matchAll(/SaropaScreen\.register\("(\w+)"/g)).map((m) => m[1]));
    assert.ok(tabs.length > 15, "the screens were found");
    assert.deepEqual(tabs.filter((t) => !BUDGETS[t]), []);
    for (const [tab, budget] of Object.entries(BUDGETS)) {
      for (const k of Object.keys(CEILING) as (keyof Budget)[]) { assert.ok(budget[k] <= CEILING[k], `${tab} ${k}`); }
    }
  });

  it("counts what is in view: closed sections by their header, More and menu buttons not at all, rows apart", () => {
    const seen = measure(panel(button, ["button", "btn hidden"],
      ["details", "", [["summary", ""], ["div", "", [button, button]]]],
      ["details", "open", [["summary", ""], ["div", "", [button]]]],
      ["details", "kit-more open", [["summary", ""], ["div", "", [button, button]]]],
      ["button", "btn kit-overflow"], ["span", "kit-row-menu", [["span", "kit-tucked", [button, button]]]],
      ["ul", "", [["li", "", [button, button, button]]]],
      ["div", "kit-confirm", [button]]));
    assert.equal(seen.controls.length, 4);
    assert.equal(seen.sections.length, 2);
    assert.deepEqual([...seen.rows.values()].map((r) => r.length), [3]);
  });

  it("a button too many fails and the message names the screen, the limit and what to do", () => {
    const many = Array.from({ length: BUDGETS.reports.controls + 1 }, () => button);
    assert.throws(() => checkDensity("reports", panel(...many)), new RegExp(`reports shows ${BUDGETS.reports.controls + 1} controls at first sight, its limit is ${BUDGETS.reports.controls}.*screen's menu`));
    assert.throws(() => checkDensity("reports", panel(["button", "btn btn-primary"], ["button", "btn btn-primary"])), /blue buttons/);
    assert.throws(() => checkDensity("new_screen", panel()), /no budget/);
    assert.doesNotThrow(() => checkDensity("reports", panel(...many.slice(1))));
  });
});
