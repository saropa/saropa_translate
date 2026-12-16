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
import { duplicateKeysArgs, duplicateKeysDoc, duplicatesLine, fixedFromCauses, fixedFromRows, fixedLine, formattedFromCauses, formattedLine } from "../../src/screens/duplicates";
import { NOTICE_CODES, SUCCESS_ONLY_CODES } from "../../src/causes";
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

// Owner decision: a run fixes a duplicate-text file before translating instead of skipping it. The fix comes back as a
// notice (a manual run), a repair-apply.v1 list or a job row's list; all three read into one shape and one sentence.
describe("duplicates fixed by a run", () => {
  const row = { file: "lib/l10n/app_ar.arb", locale: "ar", collapsed: ["a"], removed: ["b", "c"], meta_removed: ["@b"], backup_run: "duplicate-keys-1" };

  it("reads the notice and the JSON rows the same way", () => {
    const fromCause = fixedFromCauses([{ code: "duplicates_fixed", facts: { file: row.file, locale: "ar", collapsed: 1, removed: 2, keys: "b, c", run: "duplicate-keys-1" } },
      { code: "languages_skipped", facts: {} }]);
    const fromRows = fixedFromRows([row, { file: 3 }]);
    const expected = [{ file: row.file, locale: "ar", kept: 1, removed: 2, names: ["b", "c"], run: "duplicate-keys-1" }];
    assert.deepEqual(fromCause, expected);
    assert.deepEqual(fromRows, expected);
    assert.deepEqual(fixedFromRows(undefined), []);
  });

  it("words the line for this run and for the next", () => {
    const [f] = fixedFromRows([row]);
    assert.equal(fixedLine(t, f, "this"), "Duplicates removed from lib/l10n/app_ar.arb: 1 kept once, 2 removed. Translated again in this run: b, c.");
    assert.equal(fixedLine(t, f, "next"), "Duplicates removed from lib/l10n/app_ar.arb: 1 kept once, 2 removed. Translated again on the next run: b, c.");
  });

  it("is never the reason a run failed, and a locked duplicate offers its settings fix", () => {
    assert.ok(SUCCESS_ONLY_CODES.has("duplicates_fixed"));
    const locked = causeText(t, { code: "duplicate_keys_not_allowed", facts: { file: row.file, key: "b" } }, "translate");
    assert.match(locked.fix, /Allow Changes/);
    // Allow Changes is a project setting; it moved from the Settings tab to Project Settings when Settings was split.
    assert.equal(locked.action?.tab, "projectSettings");
    const skipped = causeText(t, { code: "languages_skipped", facts: { locales: "ar", reason: "duplicate_keys_not_allowed", file: row.file } }, "translate");
    assert.match(skipped.fix, /Allow Changes/);
  });

  it("no longer calls a duplicate skipped in its own cause", () => {
    const text = causeText(t, { code: "duplicate_keys", facts: { file: row.file, key: "b" } }, "translate");
    assert.doesNotMatch(`${text.line} ${text.fix}`, /skipped|Not translated/i);
  });
});

describe("files_checked: the check and format pass over the language files", () => {
  it("is a notice of a run that ended well, never the reason a run failed", () => {
    assert.ok(SUCCESS_ONLY_CODES.has("files_checked"));
    assert.ok(NOTICE_CODES.has("files_checked"));
  });

  it("a formatted pass is placed on its first language with its one Undo run", () => {
    const passes = formattedFromCauses([
      { code: "files_checked", facts: { formatted: 2, invalid: 0, locale: "de", run: "format-json-1" } },
      // A notice about a failing file only names no language: it is worded by causes.ts, not placed on a row.
      { code: "files_checked", facts: { formatted: 0, invalid: 1, file: "a.json" } },
    ] as never);
    assert.deepEqual(passes, [{ locale: "de", files: 2, run: "format-json-1" }]);
    assert.equal(formattedLine(t, passes[0]), "2 translation files were formatted in the tool's one JSON layout.");
    assert.equal(formattedLine(t, { locale: "de", files: 1, run: null }), "1 translation file was formatted in the tool's one JSON layout.");
  });

  it("a failing file names itself and its reason, and its fix says what to do and offers Open File", () => {
    const text = causeText(t, { code: "files_checked", facts: { formatted: 0, invalid: 2, file: "l10n/app_fr.arb", detail: "not valid JSON at line 4", line: 4 } }, "translate");
    assert.match(text.line, /l10n\/app_fr\.arb fails the check: not valid JSON at line 4/);
    assert.match(text.line, /2 files fail it in all/);
    assert.match(text.fix, /Correct that place by hand/);
    assert.equal(text.action?.label, "Open File");
  });

  it("a formatted pass says the backup is kept; a pass that could not save names the way out", () => {
    const done = causeText(t, { code: "files_checked", facts: { formatted: 3, invalid: 0, locale: "de" } }, "translate");
    assert.equal(done.line, "3 translation files were formatted in the tool's one JSON layout.");
    assert.match(done.fix, /kept as one backup/);
    const failed = causeText(t, { code: "files_checked", facts: { formatted: 0, invalid: 0, detail: "x is read only" } }, "translate");
    assert.match(failed.line, /checked but not formatted/);
    assert.ok(failed.action);
  });
});
