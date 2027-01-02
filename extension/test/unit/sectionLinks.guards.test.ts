/*
 * Every link to one section of a screen names a section that screen has (style guide 7.23). A wrong name is silent:
 * the link opens the screen and leaves the section closed, so only a source check catches it. A section is a
 * kit.fold / sectionFold id "tab.name", or an extra name given by `also:` or `dataset.section`. A fold id built at
 * run time cannot be read here, so a link to one fails until this test is taught that id.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { DASHBOARD, EXTENSION } from "./helpers";

/** All files under a folder with one of the extensions. */
function files(dir: string, exts: string[]): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? files(p, exts) : exts.some((x) => e.name.endsWith(x)) ? [p] : [];
  });
}

/** The ways a source names a section; each captures the screen, then the section. */
const LINKS: RegExp[] = [
  // Link markup in a message: "[words](tab:id#section)", with or without "?project=".
  /\]\(tab:([a-z]+)(?:\?[^)#"]*)?#([\w.-]+)\)/g,
  // Code that opens a screen at a section: ["tab", { section: "s" }] and open("tab", { section: "s" }).
  /"([a-z]+)",\s*\{\s*section:\s*"([\w.-]+)"/g,
  // A fix button's action: { tab: "tab", section: "s" }.
  /\btab:\s*"([a-z]+)",\s*section:\s*"([\w.-]+)"/g,
  // atSection(message, "tab", "section"): adds the section to the message's link (not the function's declaration).
  /(?<!function )\batSection\([\s\S]*?,\s*"([a-z]+)",\s*"([\w.-]+)"/g,
];

/** True when the screen's script draws a section of this name (what kit.openSection looks for). */
function hasSection(tab: string, name: string): boolean {
  const file = path.join(DASHBOARD, "js", "screens", "tabs", tab + ".js");
  if (!fs.existsSync(file)) {
    return false;
  }
  const code = fs.readFileSync(file, "utf8");
  const n = name.replace(/\./g, "\\.");
  // Settings draws one section per catalog group and names it from a variable (dataset.section = id): its groups are
  // the keys of the screen's group table.
  if (tab === "settings" && /dataset\.section = id;/.test(code) && new RegExp(`\\b${n}: "[a-z]+"`).test(
    /const BUCKET_OF = \{([^}]*)\}/.exec(code)?.[1] ?? "")) {
    return true;
  }
  // PC Settings also takes one setting's row ("row-B17", showRow): the id must be a row of the tool's catalog.
  if (tab === "settings" && name.startsWith("row-")) {
    const fixture = fs.readFileSync(path.join(EXTENSION, "test", "fixtures", "screens", "settings.ok.json"), "utf8");
    return /openSection: showRow,/.test(code) && fixture.includes(`"id": "${name.slice(4)}"`);
  }
  // Translate's cards are folds named "translate." plus the card's name.
  if (tab === "translate" && /id: "translate\." \+ id/.test(code) && new RegExp(`\\bcard\\("${n}"`).test(code)) {
    return true;
  }
  return new RegExp(`(?:kit\\.fold|sectionFold)\\(\\{\\s*id:\\s*"${tab}\\.${n}"|(?:\\balso:|dataset\\.section\\s*=)\\s*"${n}"`).test(code);
}

describe("section links", () => {
  it("every linked section exists on its screen", () => {
    // Every catalog of every language (a translation can damage a link), and the code of both sides.
    const sources = [
      ...files(DASHBOARD, [".json", ".js"]),
      ...files(path.join(EXTENSION, "src"), [".ts"]),
    ];
    let found = 0;
    const missing = new Set<string>();
    for (const file of sources) {
      // Comment lines are dropped: they give the syntax as an example ("tab:id#section"), which is not a link.
      const text = fs.readFileSync(file, "utf8").replace(/^\s*(?:\*|\/\/|\/\*).*$/gm, "");
      for (const link of LINKS) {
        for (const [, tab, name] of text.matchAll(link)) {
          found++;
          if (!hasSection(tab, name)) {
            missing.add(`${path.basename(file)}: ${tab}#${name}`);
          }
        }
      }
    }
    // Guards the guard: patterns that stop matching would otherwise pass with nothing checked.
    assert.ok(found > 20, "found " + found + " section links");
    assert.deepEqual([...missing], []);
  });
});
