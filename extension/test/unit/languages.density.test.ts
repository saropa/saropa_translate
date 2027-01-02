/*
 * Setup > Languages density limit (owner: the screens are too dense and confusing): in the default state the page
 * shows one main button and at most nine controls (in practice Translate and the section headers: the language list
 * and the Add controls are closed sections), and nothing the page used to show is gone. The one fold inside a fold is
 * a labeled expander in Fixes Needed (style guide 5.3):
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

/** The one More section at the bottom of a tab (kit.more): its parts keep their own sections inside it. */
const isMore = (e: FakeElement) => cls(e).split(/\s+/).includes("kit-more");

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

/** The fold whose header names `title`; not the More section, whose header lists the names of the sections in it. */
function foldNamed(root: FakeElement, title: string): FakeElement {
  const found = region(root).findAll((e) => tag(e) === "details" && !isMore(e) && e.children.some((c) => tag(c as FakeElement) === "summary"
    && (c as FakeElement).textContent.includes(title)));
  assert.equal(found.length, 1, `one fold named "${title}"`);
  return found[0];
}

/** Every title and aria-label of an (i) icon on the page: the tooltips that now hold the explanations. */
const tips = (root: FakeElement): string[] => region(root).findAll((e) => cls(e).includes("lang-info")).map((e) => e.getAttribute("title") || "");

/** Folds below folds, and the deepest chain of fold or card containers; More is the one container a section may sit in. */
function nesting(root: FakeElement) {
  const top = region(root);
  const isBox = (e: FakeElement) => (tag(e) === "details" && !isMore(e)) || cls(e).split(/\s+/).includes("kit-card");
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
      // Budget is 9: Translate and the section headers.
      assert.ok(page.length <= 9, `${page.length} controls: ${page.map((e) => e.textContent || tag(e)).join(" | ")}`);
      assert.equal(blueButtons(s.root).length, 1, "exactly one blue button");
    });
  }

  it("a healthy project shows Translate and two closed sections; the rest is in the screen's menu", () => {
    const root = screen(stateFor()).root;
    const { page, rows } = visible(root);
    assert.deepEqual(page.map(tag), ["button", "summary", "summary"]);
    assert.equal(page[0].textContent, "Translate 48 Texts");
    assert.deepEqual(page.slice(1).map((e) => e.textContent.replace(/Problem|Reading|\d+/g, "")), ["Selected Languages", "Add New Languages"]);
    // The menu names every section set up once, so none is out of sight without a name.
    const top = root.findAll((e) => cls(e).includes("screen-menu"))[0];
    top.click();
    let doc: FakeElement = root;
    while (doc.parentNode) { doc = doc.parentNode as FakeElement; }
    const names = doc.findAll((e) => cls(e).includes("kit-menu-item")).map((e) => e.textContent);
    for (const name of ["Model for each language", "Files, changes, commits and old project data", "Tone and wording"]) { assert.ok(names.includes(name), names.join()); }
    // The language rows wait inside their closed section.
    assert.equal(rows.length, 0);
    // The header's pill is the number of languages selected.
    const selected = foldNamed(screen(stateFor()).root, "Selected Languages");
    assert.ok(!selected.hasAttribute("open"));
    assert.equal(selected.findAll((e) => cls(e).includes("kit-fold-count"))[0].textContent, "8");
  });

  it("folds never nest and a card sits at most one level inside a fold, in every state", () => {
    for (const [, state] of defaults) {
      const n = nesting(screen(state).root);
      assert.equal(n.foldInFold, 0, "no fold inside a fold");
      assert.ok(n.deepest <= 2, `containers nest ${n.deepest} deep`);
    }
  });

  it("at most five folds on the page with nothing to fix, besides More", () => {
    for (const [, state] of defaults) {
      assert.ok(region(screen(state).root).findAll((e) => tag(e) === "details" && !isMore(e)).length <= 5);
    }
  });
});

describe("languages sections", () => {
  const note = (ruleId: string, evidence: string) => ({ ruleId, evidence, level: "attention", title: "Literal text",
    detail: "Literal text in the manifest.", fix: "Replace it.", ref: null, gone: false });
  const literal = () => stateFor({ notes: [note("manifest.literal_string", "package.json:1")] });
  const fixesOn = (fold: FakeElement) => fold.findAll((e) => cls(e).includes("kit-fold-fixes") && !e.hidden);

  it("Fixes Needed is a closed section with its count and button on the header; absent with nothing to fix", () => {
    const fold = foldNamed(screen(literal()).root, "Fixes Needed");
    assert.ok(!fold.hasAttribute("open"));
    assert.equal(fold.findAll((e) => cls(e).includes("kit-fold-count"))[0].textContent, "1");
    assert.ok(fixesOn(fold)[0].findAll((e) => tag(e) === "button" && e.textContent === "Fix Literal Text").length === 1);
    // The card's places are a closed expander below the fix button.
    const inner = fold.findAll((e) => tag(e) === "details" && e !== fold);
    assert.equal(inner.length, 1);
    assert.ok(!inner[0].hasAttribute("open"));
    assert.ok(!region(screen(stateFor()).root).textContent.includes("Fixes Needed"));
  });

  const head = (fold: FakeElement) => fold.children.filter((c) => tag(c as FakeElement) === "summary")[0] as FakeElement;

  it("a section with a warning closed by hand gets its fix button back on the header", () => {
    const s = screen(literal(), { "languages.fixes": true });
    const fold = foldNamed(s.root, "Fixes Needed");
    assert.equal(fixesOn(fold).length, 0);
    head(fold).fire("click");
    assert.ok(!fold.hasAttribute("open"));
    assert.equal(fixesOn(fold)[0].findAll((e) => tag(e) === "button" && e.textContent === "Fix Literal Text").length, 1);
  });

  it("a header fix button opens its section before it runs", () => {
    const s = screen(literal());
    const fold = foldNamed(s.root, "Fixes Needed");
    fixesOn(fold)[0].findAll((e) => tag(e) === "button")[0].click();
    assert.ok(fold.hasAttribute("open"));
    assert.equal(s.posted.filter((m) => m.op === "previewManifestText").length, 1);
  });

  it("Fixes Needed stays when the check failed and no language is listed", () => {
    const s = screen({ ...literal(), view: "failed", error: { line: "The check failed.", ref: null }, languages: [] });
    assert.ok(foldNamed(s.root, "Fixes Needed"));
  });

  const goTo = (s: ReturnType<typeof screen>, section: string) => s.send({ type: "section", tab: "languages", section });

  it("a go-to opens its sections without a redraw, so what is open inside them stays", () => {
    const s = screen(stateFor());
    const add = foldNamed(s.root, "Add New Languages");
    const inside = add.findAll((e) => tag(e) === "button")[0];
    goTo(s, "languages");
    assert.ok(foldNamed(s.root, "Selected Languages").hasAttribute("open"));
    assert.ok(add.hasAttribute("open"));
    // The same elements: nothing was drawn again (an open pick list lives in them), and no op went to the host.
    assert.equal(foldNamed(s.root, "Add New Languages"), add);
    assert.equal(add.findAll((e) => tag(e) === "button")[0], inside);
    assert.deepEqual(s.posted.filter((m) => m.type === "op"), []);
  });

  it("a go-to waits for a section drawn by later data, is and is used once", () => {
    const s = screen(stateFor({ view: "first_check" }));
    goTo(s, "files");
    s.update(stateFor());
    const fold = () => foldNamed(s.root, "Files, changes, commits and old project data");
    assert.ok(fold().hasAttribute("open"));
    (fold().children.filter((c) => tag(c as FakeElement) === "summary")[0] as FakeElement).fire("click");
    s.update(stateFor({ missing: 1 }));
    assert.ok(!fold().hasAttribute("open"), "not replayed over the person's close");
    // Fixes Needed appears only once the settings check answered: the request waits for it.
    goTo(s, "fixes");
    s.update(literal());
    assert.ok(foldNamed(s.root, "Fixes Needed").hasAttribute("open"));
  });

  it("every section a link can name is drawn by this page", () => {
    for (const [name, title] of [["selected", "Selected Languages"], ["add", "Add New Languages"], ["model", "Model for each language"],
      ["files", "Files, changes, commits and old project data"], ["git", "Files, changes, commits and old project data"],
      ["wording", "Tone and wording"], ["fixes", "Fixes Needed"]]) {
      const s = screen(literal());
      goTo(s, name);
      assert.ok(foldNamed(s.root, title).hasAttribute("open"), name);
    }
  });

  it("the Save to Project bar is outside every section", () => {
    const base = stateFor();
    const save = { changes: 1, fields: ["dnt_terms"], refused: [], items: [{ field: "dnt_terms", added: [], removed: [] }] };
    const s = screen({ ...base, config: { ...base.config!, save } });
    assert.ok(visible(s.root).page.some((e) => e.textContent === "Save to Project"));
  });

  it("Add New Languages says Needs attention while no list file is chosen, with its fix on the closed header", () => {
    const fold = foldNamed(screen(stateFor({ lists: { state: "unclear", text: "Name the list file.", choices: [] } })).root, "Add New Languages");
    assert.ok(!fold.hasAttribute("open"));
    assert.ok(fold.textContent.includes("Needs attention"));
    assert.ok(fixesOn(fold)[0].textContent.includes("Name the list file."));
  });

  it("a section the person clicked inside stays open when the next state draws it again", () => {
    const state = stateFor({ lists: { state: "found", text: "Found.", choices: [], note: { level: "ok", line: "Stored." } } });
    const s = screen(state);
    const fold = foldNamed(s.root, "Add New Languages");
    assert.ok(fold.hasAttribute("open"), "a result inside opens it");
    // fire() bubbles to the section body, as a browser click does.
    fold.findAll((e) => tag(e) === "button")[0].fire("click");
    s.update({ ...state, lists: { ...state.lists!, note: null } });
    assert.ok(foldNamed(s.root, "Add New Languages").hasAttribute("open"));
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
    const open = screen(stateFor(warn));
    assert.equal(fixesOf(open.root).length, 0);
    // Closed by hand: the header gets the fix back without a redraw.
    const fold = foldNamed(open.root, "Files, changes, commits and old project data");
    (fold.children.filter((c) => tag(c as FakeElement) === "summary")[0] as FakeElement).fire("click");
    assert.equal(fixesOf(open.root).length, 1);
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
      "English file:", "Changes to this project's files", "Allowed", "Git", "Commit the translation files after each run", "Push after committing",
      "After translating", "2 steps after translating, 1 run by themselves.", "Notes about the project's scripts and files"]) {
      assert.ok(text.includes(word), `"${word}" is inside the files fold`);
    }
    const labels = fold.findAll((e) => isControl(e)).map((e) => e.textContent || e.getAttribute("aria-label") || "");
    for (const control of ["Choose English File…", "Change Folder…", "Change File…", "Open After Translating", "Changes to this project's files",
      "Commit the translation files after each run", "Push after committing", "Open Issues"]) {
      assert.ok(labels.includes(control), `the control "${control}" is inside the files fold`);
    }
  });

  it("tone, app description, reuse, online services, background runs, regional English and names are in the wording fold", () => {
    const s = screen(rich());
    const fold = foldNamed(s.root, wording);
    const text = fold.textContent;
    for (const word of ["How this project is translated", "Tone", "What this app is", "Reuse translations from other projects", "Reuse per language",
      "Online services may receive this project's texts", "Background: on for this project.", "Regional English and varieties",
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
      "Commits the translation files a run changed, when it ends. The commit check still applies.",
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
    assert.ok(foldNamed(s.root, "Selected Languages").findAll((e) => e.textContent === "Keep This List").length >= 1);
  });
});

describe("languages: a refused switch is put back", () => {
  // Fix: the Git switches flipped and disabled themselves on click; a refusal sent a state that redrew nothing, so they
  // stayed flipped and disabled with "Saving" beside them.
  it("a Git switch the tool left unchanged flips back, is enabled again and the card says nothing changed", () => {
    const st = rich();
    const s = screen(st);
    const sw = s.root.findAll((e) => e.getAttribute("role") === "switch" && e.getAttribute("aria-label") === "Commit the translation files after each run")[0];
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
