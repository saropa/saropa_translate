/* Prerequisites (owner, 2026-11-29): the setup check's items, consent text and fix command lines. */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { attentionText, checkCommand, consentText, fixCommand, fixable, needsAttention, parseItems, terminalText } from "../../src/setup";
import { REPO, t } from "./helpers";

/** The WS22 fixture: the same list `setup check --json` prints. */
const ITEMS_TEXT = fs.readFileSync(path.join(REPO, "scripts", ".shared", "hub", "tests", "fixtures", "report", "setup_items.json"), "utf8");

describe("setup check output", () => {
  const items = parseItems(ITEMS_TEXT)!;

  it("parses the item list and rejects anything else", () => {
    assert.equal(items.length, 5);
    assert.equal(parseItems("No stored PC profile yet."), null);
    assert.equal(parseItems('[{"state": "ok"}]'), null);
  });

  it("fixable and manual items need attention; ok and unknown do not", () => {
    assert.deepEqual(needsAttention(items).map((i) => i.item_id).sort(),
      ["folders.cache", "gpu.sysmem_fallback", "models.installed:fixture/measured:q4"]);
    assert.deepEqual(fixable(items).map((i) => i.item_id).sort(), ["folders.cache", "models.installed:fixture/measured:q4"]);
    assert.equal(attentionText(needsAttention(items), t),
      "Translation setup: 2 item(s) can be fixed with a click, 1 need steps by hand.");
  });

  it("the consent text shows the preview and the download size before any click", () => {
    const download = items.find((i) => i.fix_kind === "download")!;
    const text = consentText(download, t);
    assert.ok(text.includes(download.preview[0]));
    assert.ok(text.includes("Download size: about 6 GB (estimate)"));
  });
});

describe("command lines", () => {
  it("the check is read only and JSON", () => {
    assert.deepEqual(checkCommand("R", ["py", "-3"], "", false), { file: "py", args: ["-3", path.join("R", "scripts", "translate.py"), "setup", "check", "--json"] });
    assert.deepEqual(checkCommand("R", ["python3"], "D", false).args.slice(-2), ["--settings-dir", "D"]);
    assert.equal(checkCommand("R", ["python3"], "", true).args.at(-1), "--updates");
  });

  it("a fix runs the CLI, which asks for a typed yes itself (no --yes, no piped input)", () => {
    const parts = fixCommand("R", ["py", "-3"], "", "folders.cache", false);
    assert.equal(fixCommand("R", ["py"], "", "ollama.update", true).at(-1), "--updates");
    assert.deepEqual(parts.slice(-3), ["setup", "fix", "folders.cache"]);
    assert.ok(!parts.some((p) => /yes|confirm/i.test(p)));
  });

  it("terminal text quotes paths with spaces for PowerShell", () => {
    assert.equal(terminalText(["py", "-3", "D:\\src\\saropa_translate\\scripts\\translate.py", "setup", "fix", "a:b/c"]),
      "py -3 D:\\src\\saropa_translate\\scripts\\translate.py setup fix a:b/c");
    assert.equal(terminalText(["C:\\Program Files\\Python\\python.exe", "x"]), "& 'C:\\Program Files\\Python\\python.exe' x");
  });
});
