/*
 * Setup > Languages density limit (owner: the screens are too dense and confusing): in the default state the page
 * shows one main button and at most nine controls (the budget was six until the Add Top 10 / Top 20 buttons and the Model for each language fold were added on purpose; Bring In Old Project Data is a section of the Files, changes, commits
 * and old project data fold, so it adds no control of its own), folds never nest, and nothing the page used to show is gone:
 * every item that left the surface is inside a labelled fold or the tooltip of an (i) icon.
 *
 * "Visible control" means what a person can click without opening anything: a button, link, input, drop-down,
 * switch or fold header (a closed fold counts as its one header) that is not hidden and not inside a closed fold.
 * The per-language remove x belongs to a list row and is counted apart (the audit's budget excludes list rows).
 *
 * Everything runs in the fake DOM against fixture states; no process starts and nothing is written.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { LanguagesState, languagesState } from "../../src/screens/tabs/languages";
import { blueButtons, FakeElement } from "./fakeDom";
import { FIXTURES } from "./helpers";
import { fakeCtx, results, screen, siteResults } from "./languagesHarness";

const CHOICES = JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", "languages-choices.json"), "utf8"));

/** The fixture state, never with an inline question open. */
const stateFor = (over: Record<string, unknown> = {}, site = false) =>
  ({ ...languagesState(fakeCtx(site ? siteResults() : results()).ctx), confirm: null, ...over }) as LanguagesState;

/** The page region of a drawn screen (the screen header and run bars around it are not this tab's). */
const region = (root: FakeElement): FakeElement => root.findAll((e) => (e.getAttribute("class") || "") === "kit-tab lang")[0];

const tag = (e: FakeElement) => e.tagName.toLowerCase();
const cls = (e: FakeElement) => e.getAttribute("class") || "";

/** True for the elements a person can act on. */
function isControl(e: FakeElement): boolean {
  const k = tag(e);
  return k === "button" || k === "select" || k === "textarea" || k === "summary" || (k === "input" && e.getAttribute("type") !== "hidden")
    // An inline link inside a sentence (a "[words](tab:id)" pointer, kit-pathlink) names a place; it is not one more
    // control competing for attention, so the density budget does not count it.
    || (k === "a" && e.hasAttribute("href") && !(e.getAttribute("class") || "").includes("kit-pathlink"));
}

/** True when something between the element and the region hides it: a hidden attribute or a closed fold's body. */
function hiddenInside(e: FakeElement, top: FakeElement): boolean {
  let child: FakeElement | null = null;
  for (let at: FakeElement | null = e; at && at !== top; child = at, at = at.parentNode as FakeElement | null) {
    if (at.hidden) { return true; }
    // A closed fold shows only its header (the summary); everything else in it waits for a click.
    if (tag(at) === "details" && !at.hasAttribute("open") && child && tag(child) !== "summary") { return true; }
  }
  return false;
}

/** The controls shown now, split into the ones in list rows (a language's remove x) and the rest. */
function visible(root: FakeElement) {
  const top = region(root);
  const all = top.findAll((e) => isControl(e) && !hiddenInside(e, top));
  const inRow = (e: FakeElement) => { for (let at: FakeElement | null = e; at && at !== top; at = at.parentNode as FakeElement | null) { if (tag(at) === "li") { return true; } } return false; };
  return { page: all.filter((e) => !inRow(e)), rows: all.filter(inRow) };
}

/** The fold whose header names `title`. */
function foldNamed(root: FakeElement, title: string): FakeElement {
  const found = region(root).findAll((e) => tag(e) === "details" && e.children.some((c) => tag(c as FakeElement) === "summary"
    && (c as FakeElement).textContent.includes(title)));
  assert.equal(found.length, 1, `one fold named "${title}"`);
  return found[0];
}

/** Every title and aria-label of an (i) icon on the page: the tooltips that now hold the explanations. */
const tips = (root: FakeElement): string[] => region(root).findAll((e) => cls(e).includes("lang-info")).map((e) => e.getAttribute("title") || "");

/** Folds below folds, and the deepest chain of fold or card containers. */
function nesting(root: FakeElement) {
  const top = region(root);
  const isBox = (e: FakeElement) => tag(e) === "details" || cls(e).split(/\s+/).includes("kit-card");
  let foldInFold = 0;
  let deepest = 0;
  top.findAll((e) => isBox(e)).forEach((e) => {
    let chain = 0;
    for (let at: FakeElement | null = e; at && at !== top; at = at.parentNode as FakeElement | null) {
      if (isBox(at)) { chain += 1; if (at !== e && tag(at) === "details" && tag(e) === "details") { foldInFold += 1; } }
    }
    deepest = Math.max(deepest, chain);
  });
  return { foldInFold, deepest };
}

/** A project that needs everything the page can show: names, page texts, notes, Git, steps, choices and regional rows. */
const rich = () => stateFor({
  afterSteps: { total: 2, auto: 1 },
  git: { commitAfterReview: true, pushAfterCommit: false, canSave: true, saveFailed: false },
  runSettings: CHOICES.runSettings, projectSettings: CHOICES.projectSettings, background: CHOICES.background,
}, true);

describe("languages density: the default state", () => {
  // The states a person meets without anything wrong: a healthy project, the default list, no language yet, a site.
  const defaults: [string, LanguagesState][] = [
    ["a healthy project", stateFor()],
    ["a site with names kept in English", stateFor({}, true)],
    ["the default languages not yet kept", stateFor({ fromDefaults: true })],
    ["no language chosen yet", stateFor({ languages: [], missing: 0 })],
    ["every kind of setting shown", rich()],
  ];

  for (const [name, state] of defaults) {
    it(`${name}: one main button and at most nine controls`, () => {
      const s = screen(state);
      assert.deepEqual(s.errors, []);
      const { page } = visible(s.root);
      // Budget is 9: Translate, the Add pick list and button, Add Top 10 and Top 20, the three fold headers, and Keep This List while the default list is unconfirmed.
      assert.ok(page.length <= 9, `${page.length} controls: ${page.map((e) => e.textContent || tag(e)).join(" | ")}`);
      assert.equal(blueButtons(s.root).length, 1, "exactly one blue button");
    });
  }

  it("a healthy project shows eight: Translate, the Add pick list and button, the two Add Top buttons, and the three fold headers", () => {
    const { page, rows } = visible(screen(stateFor()).root);
    assert.deepEqual(page.map(tag), ["button", "select", "button", "button", "button", "summary", "summary", "summary"]);
    assert.equal(page[0].textContent, "Translate 48 Texts");
    assert.equal(page[2].textContent, "Add Arabic");
    // Add Top 10 / Top 20 (1e18338c) sit right after the single Add button; the Model for each language fold (1689b480) is the first fold.
    assert.deepEqual(page.slice(3, 5).map((e) => e.textContent), ["Add Top 10 Languages", "Add Top 20 Languages"]);
    assert.deepEqual(page.slice(5).map((e) => e.textContent.replace(/Problem|Reading|\d+/g, "")),
      ["Model for each language", "Files, changes, commits and old project data", "Tone and wording"]);
    // One remove x per language is a list row, counted apart.
    assert.equal(rows.length, 8);
  });

  it("folds never nest and a card sits at most one level inside a fold, in every state", () => {
    for (const [, state] of defaults) {
      const n = nesting(screen(state).root);
      assert.equal(n.foldInFold, 0, "no fold inside a fold");
      assert.ok(n.deepest <= 2, `containers nest ${n.deepest} deep`);
    }
  });

  it("at most three folds on the page", () => {
    for (const [, state] of defaults) {
      assert.ok(region(screen(state).root).findAll((e) => tag(e) === "details").length <= 3);
    }
  });
});

describe("languages density: states with a warning keep the fix in the same section", () => {
  it("no translation file: the fold opens by itself and Choose English File is visible in it", () => {
    const s = screen(stateFor({ view: "no_files" }));
    const fold = foldNamed(s.root, "Files, changes, commits and old project data");
    assert.ok(fold.hasAttribute("open"));
    assert.ok(visible(s.root).page.some((e) => e.textContent === "Choose English File…"));
    assert.ok(fold.textContent.includes("No translation file was found. Choose the English file to start."));
    // The blocked state may show more than the default, but never more than the budget of 15 (12 plus the two Add Top buttons and the Model for each language fold header).
    assert.ok(visible(s.root).page.length <= 15, String(visible(s.root).page.length));
  });

  it("changes not allowed: the fold opens, shows the switch and says to turn it on, and its header carries the warning", () => {
    const s = screen(stateFor({ approval: "needed", approvalSwitch: { allowed: false, token: "tok:approval" } }));
    const fold = foldNamed(s.root, "Files, changes, commits and old project data");
    assert.ok(fold.hasAttribute("open"));
    assert.ok(visible(s.root).page.some((e) => e.getAttribute("role") === "switch" && e.getAttribute("aria-label") === "Changes to this project's files"));
    assert.ok(fold.textContent.includes("Turn on the switch so translations can be written to this project."));
    assert.ok(fold.findAll((e) => cls(e).includes("kit-status")).length >= 1, "one status icon on the header");
    assert.ok(visible(s.root).page.length <= 15, String(visible(s.root).page.length));
  });

  it("notes about the project's scripts never color this page: a neutral line and Open Issues instead", () => {
    const s = screen(stateFor({}, true));
    const fold = foldNamed(s.root, "Files, changes, commits and old project data");
    const header = fold.children.filter((c) => tag(c as FakeElement) === "summary")[0] as FakeElement;
    // No level on the header and never the old "open it for the fix" line.
    assert.ok(!header.textContent.includes("Open this section for the fix."));
    assert.equal(fold.findAll((e) => cls(e).includes("level-problem")).length, 0);
    assert.ok(fold.textContent.includes("are listed on Check > Issues"));
  });

  it("a closed fold with a warning shows its reason and fix button on the header, an open one does not", () => {
    const warn = { approval: "needed", approvalSwitch: { allowed: false, token: "tok:approval" } };
    const fixesOf = (root: FakeElement) => foldNamed(root, "Files, changes, commits and old project data")
      .findAll((e) => cls(e).includes("kit-fold-fixes") && !e.hidden);
    // Closed by the user: the header says why and holds Allow Changes (never "Open this section for the fix").
    const closed = screen(stateFor(warn), { "languages.files": false });
    const shown = fixesOf(closed.root);
    assert.equal(shown.length, 1);
    assert.ok(shown[0].textContent.includes("Turn on the switch so translations can be written to this project."));
    assert.ok(shown[0].findAll((e) => tag(e) === "button" && e.textContent === "Allow Changes").length === 1);
    assert.ok(!foldNamed(closed.root, "Files, changes, commits and old project data").textContent.includes("Open this section for the fix."));
    // Open (the default for this warning): the fix is inside, so the header carries none.
    assert.equal(fixesOf(screen(stateFor(warn)).root).length, 0);
  });
});

describe("languages density: nothing is removed, it moved", () => {
  const files = "Files, changes, commits and old project data";
  const wording = "Tone and wording";

  it("translation files, notes, the changes switch, Git and the After Translating line are in the files fold", () => {
    const s = screen(rich());
    const fold = foldNamed(s.root, files);
    const text = fold.textContent;
    for (const word of ["Translation files", "Page texts: 42 pages, 19,535 texts", "i18n/catalogs", "Flutter app texts", "Translation files folder:",
      "English file:", "Changes to this project's files", "Allowed", "Git", "After review, commit the translation files", "Push after committing",
      "After translating", "2 steps after translating, 1 run by themselves.", "Notes about the project's scripts and files"]) {
      assert.ok(text.includes(word), `"${word}" is inside the files fold`);
    }
    const labels = fold.findAll((e) => isControl(e)).map((e) => e.textContent || e.getAttribute("aria-label") || "");
    for (const control of ["Choose English File…", "Change Folder…", "Change File…", "Open After Translating", "Changes to this project's files",
      "After review, commit the translation files", "Push after committing", "Open Issues"]) {
      assert.ok(labels.includes(control), `the control "${control}" is inside the files fold`);
    }
  });

  it("tone, app description, reuse, online services, background runs, regional English and names are in the wording fold", () => {
    const s = screen(rich());
    const fold = foldNamed(s.root, wording);
    const text = fold.textContent;
    for (const word of ["How this project is translated", "Tone", "What this app is", "Reuse translations from other projects", "Reuse per language",
      "Online services may receive this project's texts", "Background runs: this project is included.", "Regional English and varieties",
      "Names kept in English", "Saropa", "Flutter"]) {
      assert.ok(text.includes(word), `"${word}" is inside the wording fold`);
    }
    const labels = fold.findAll((e) => isControl(e)).map((e) => e.textContent || e.getAttribute("aria-label") || "");
    for (const control of ["Open Projects", "Add Name", "Stop keeping Flutter in English", "Online services may receive this project's texts"]) {
      assert.ok(labels.includes(control), `the control "${control}" is inside the wording fold`);
    }
    // The count the names fold carried in its header is on the section's title now.
    assert.ok(fold.findAll((e) => cls(e).includes("kit-count")).some((e) => e.textContent === "2"));
  });

  it("the per-language reuse choice (a fold inside the run part) is a titled part of the section, with its pick lists", () => {
    const fold = foldNamed(screen(rich()).root, wording);
    assert.equal(fold.findAll((e) => tag(e) === "details").length, 0);
    assert.ok(fold.findAll((e) => tag(e) === "select" && String(e.getAttribute("aria-label")).includes("Chinese")).length >= 1);
  });

  it("each explanation that was a paragraph is the tooltip of an (i) icon, with the same words", () => {
    const tooltips = tips(screen(rich()).root);
    for (const sentence of ["Every change keeps a backup.",
      "Where the tool reads and writes this project's translation files.",
      "Where Translate's Update Flutter Text List reads the app's texts from.",
      "These names stay in English in every language, such as product and brand names.",
      "Commits only the changed translation files, once a translation run ends and nothing in them waits in [Review](tab:review).",
      "Pushes the commit the tool just made.",
      "Saropa Translate's record files are never committed by themselves. Translate > Commit lists them, unticked."]) {
      assert.ok(tooltips.includes(sentence), `tooltip: ${sentence}`);
    }
  });

  it("an (i) icon is named by its words for a keyboard or screen reader user and is not a control", () => {
    const top = region(screen(rich()).root);
    const icons = top.findAll((e) => cls(e).includes("lang-info"));
    assert.ok(icons.length >= 7);
    for (const icon of icons) {
      assert.equal(icon.getAttribute("aria-label"), icon.getAttribute("title"));
      assert.ok(!isControl(icon));
    }
  });

  it("a row's missing plural or ordinal check keeps its sentence and reason in the (i) tooltip", () => {
    const base = stateFor();
    const languages = base.languages.map((r) => (r.locale === "de" ? { ...r, checks: { plural: false, ordinal: false } } : r));
    const tooltips = tips(screen({ ...base, languages }).root);
    assert.ok(tooltips.includes("Plural forms and ordinals not checked Saropa Translate has no rule for this language yet, so that check is skipped."));
  });

  it("the share translated stays on each row; the default-languages sentence and its button stay visible", () => {
    const s = screen(stateFor({ fromDefaults: true }));
    assert.ok(region(s.root).textContent.includes("99% translated"));
    assert.ok(visible(s.root).page.some((e) => e.textContent === "Keep This List"));
  });
});

describe("languages: a refused switch is put back", () => {
  // Fix: the Git switches flipped and disabled themselves on click; a refusal sent a state that redrew nothing, so they
  // stayed flipped and disabled with "Saving" beside them.
  it("a Git switch the tool left unchanged flips back, is enabled again and the card says nothing changed", () => {
    const st = rich();
    const s = screen(st);
    const sw = s.root.findAll((e) => e.getAttribute("role") === "switch" && e.getAttribute("aria-label") === "After review, commit the translation files")[0];
    assert.ok(sw, "the Git switch is drawn");
    const was = sw.getAttribute("aria-checked");
    sw.click();
    assert.notEqual(sw.getAttribute("aria-checked"), was);
    assert.equal(sw.disabled, true);
    s.update(st);
    assert.equal(sw.getAttribute("aria-checked"), was, "back to the saved value");
    assert.equal(sw.disabled, false, "enabled for a retry");
    assert.ok(s.root.textContent.includes("Nothing was changed"));
  });
});
