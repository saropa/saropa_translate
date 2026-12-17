/**
 * The Add Top 10 / Top 20 Languages lists and their dedupe: pure data and logic, nothing starts a process.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { TOP_LANGUAGES, topLanguagesChoice } from "../../src/screens/tabs/topLanguages";

/** Every tag the tool could offer, as the project-config `available` list gives them. */
const ALL = TOP_LANGUAGES.map((locale) => ({ locale, name: locale.toUpperCase() }));

describe("top languages list", () => {
  it("has twenty distinct tags, so the top 10 is the first ten of the top 20", () => {
    assert.equal(TOP_LANGUAGES.length, 20);
    assert.equal(new Set(TOP_LANGUAGES).size, 20);
    const ten = topLanguagesChoice(10, [], ALL).add;
    const twenty = topLanguagesChoice(20, [], ALL).add;
    assert.deepEqual(twenty.slice(0, 10), ten);
  });

  it("adds every language of the list when the project has none, in ranking order", () => {
    assert.deepEqual(topLanguagesChoice(10, [], ALL).add, TOP_LANGUAGES.slice(0, 10));
  });

  it("never adds a language the project already has, under any region tag (pt-BR is Portuguese)", () => {
    const c = topLanguagesChoice(10, ["de", "es", "pt-BR", "zh"], ALL, new Map([["pt-br", "Portuguese (Brazil)"]]));
    assert.ok(!c.add.includes("pt") && !c.add.includes("es") && !c.add.includes("zh"));
    assert.deepEqual(c.included.map((i) => i.locale), ["zh", "es", "pt-BR"]);
    assert.equal(c.included[2].name, "Portuguese (Brazil)");
  });

  it("matches tags regardless of case and underscore, so a stored pt_br still counts", () => {
    assert.ok(!topLanguagesChoice(10, ["PT_br"], ALL).add.includes("pt"));
  });

  it("skips a language the tool does not offer", () => {
    const c = topLanguagesChoice(10, [], ALL.filter((a) => a.locale !== "hi"));
    assert.ok(!c.add.includes("hi"));
    assert.equal(c.add.length, 9);
  });

  it("matches offered tags regardless of case and underscore", () => {
    // Fix: an offered "ZH" used to miss the bare tag "zh", so Chinese was silently skipped.
    const c = topLanguagesChoice(10, [], [{ locale: "ZH", name: "Chinese" }, { locale: "hi", name: "Hindi" }]);
    assert.deepEqual(c.add, ["zh", "hi"]);
  });

  it("has nothing to add when the whole list is included, and names what is included", () => {
    const c = topLanguagesChoice(10, TOP_LANGUAGES.slice(0, 10), ALL);
    assert.deepEqual(c.add, []);
    assert.equal(c.included.length, 10);
  });
});
