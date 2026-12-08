/*
 * Remove Duplicate Texts and skipped languages (owner bug report, contacts): one language file that lists a text twice
 * stopped the count, the run and Repair for every language. These pin the words and the in-place fix: the cause offers
 * Remove Duplicate Texts only on the tabs that run it (Translate, Problems), Open File elsewhere; the count's skipped
 * languages are read; the result line says what was kept once and what was removed.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { REMOVE_DUPLICATES_OP, causeText, isRemoveDuplicates, removeDuplicatesKey, removeDuplicatesLocale, screenFix } from "../../src/causes";
import { unreadableLanguages } from "../../src/checks/kinds/flutter";
import { duplicateKeysArgs, duplicateKeysDoc, duplicatesLine } from "../../src/screens/duplicates";
import { t } from "./helpers";

/** A project folder with the named file in it, so Open File has something to open. */
function folderWith(file: string): string {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "dupes-"));
  fs.mkdirSync(path.dirname(path.join(folder, file)), { recursive: true });
  fs.writeFileSync(path.join(folder, file), "{}");
  return folder;
}

describe("duplicate texts: cause words and the in-place fix", () => {
  const file = "lib/l10n/app_ar.arb";

  it("a duplicate names the file and the text, and offers Remove Duplicate Texts", () => {
    const text = causeText(t, { code: "duplicate_keys", facts: { file, key: "zodiacThemeCareer05", detail: "x" } });
    assert.match(text.line, /app_ar\.arb lists the text zodiacThemeCareer05 more than once/);
    assert.equal(text.action?.op, REMOVE_DUPLICATES_OP);
    assert.equal(text.action?.label, "Remove Duplicate Texts");
  });

  it("the fix acts in place on Translate and Problems, and is Open File elsewhere", () => {
    const folder = folderWith(file);
    const issued: string[] = [];
    const where = { project: { folder }, ref: () => "file-token", oneClick: (key: string) => { issued.push(key); return "tok"; } };
    const action = causeText(t, { code: "duplicate_keys", facts: { file, locale: "ar" } }).action;
    assert.deepEqual(screenFix(action, { ...where, tab: "translate" }), { label: "Remove Duplicate Texts", token: "tok" });
    assert.deepEqual(screenFix(action, { ...where, tab: "problems" }), { label: "Remove Duplicate Texts", token: "tok" });
    assert.deepEqual(screenFix(action, { ...where, tab: "review" }), { label: "Open File", ref: "file-token" });
    // One key per file and language, which names the row the result goes to.
    assert.deepEqual(issued, [removeDuplicatesKey(file, "ar"), removeDuplicatesKey(file, "ar")]);
    assert.equal(removeDuplicatesLocale(removeDuplicatesKey(file, "ar")), "ar");
    assert.equal(removeDuplicatesLocale(removeDuplicatesKey(file, null)), "");
    assert.ok(isRemoveDuplicates({ kind: "removeDuplicates", file, locale: null }));
    assert.ok(!isRemoveDuplicates({ kind: "removeDuplicates" }));
  });

  it("a skipped language names the languages and, for a duplicate, the fix button", () => {
    const dup = causeText(t, { code: "languages_skipped", facts: { locales: "ar, fr", file, reason: "duplicate_keys", locale: "ar" } });
    assert.match(dup.line, /Not translated: ar, fr/);
    assert.equal(dup.action?.op, REMOVE_DUPLICATES_OP);
    const other = causeText(t, { code: "languages_skipped", facts: { locales: "de", file: "de.arb", reason: "file_unreadable", detail: "bad comma" } });
    assert.match(other.fix, /Correct de\.arb: bad comma\. Then translate again\./);
    assert.equal(other.action?.op, undefined);
  });
});

describe("duplicate texts: the count and the result", () => {
  it("reads the count's skipped languages and drops malformed rows", () => {
    assert.deepEqual(unreadableLanguages([{ locale: "ar", file: "a.arb", code: "duplicate_keys", detail: "d", key: "k" }, { locale: 3 }, null]),
      [{ locale: "ar", file: "a.arb", code: "duplicate_keys", detail: "d", key: "k" }]);
    assert.deepEqual(unreadableLanguages(undefined), []);
  });

  it("words what was kept once and names what was removed", () => {
    const doc = duplicateKeysDoc({ schema: "duplicate-keys.v1", file: "a.arb", locale: "ar", applied: true, written: true,
      collapsed: ["x", "y"], removed: ["z"], meta_removed: ["@z"], refused: null, backup: "B", backup_run: "run-1" });
    assert.ok(doc);
    assert.equal(duplicatesLine(t, doc!), "Duplicates removed from a.arb: 2 kept once, 1 removed. Translated again on the next run: z.");
    assert.equal(duplicateKeysDoc({ schema: "other" }), null);
    assert.deepEqual(duplicateKeysArgs("contacts", "a.arb"), ["duplicate_keys", "contacts", "--file", "a.arb", "--apply", "--json"]);
  });
});
