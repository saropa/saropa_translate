/*
 * Which file name parts are language tags (src/git/languageTags.ts), which decides what the Commit screen lists
 * and what an automatic commit takes.
 *
 * Isolation: only a fixture file is read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { isLanguageTag } from "../../src/git/languageTags";
import { FIXTURES } from "./helpers";

describe("language tags", () => {
  it("accepts every language the tool offers and the spellings platforms use in file names", () => {
    const offered = (JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", "project-config.ok.json"), "utf8")) as
      { available: { locale: string }[] }).available.map((a) => a.locale);
    // An empty list would pass the check below without testing anything.
    assert.ok(offered.length > 40);
    const spelled = ["pt_BR", "PT-br", "zh_Hans_CN", "es-419", "pt-rBR", "b+sr+Latn", "b+es+419", "sr@latin",
      "ca@valencia", "ca-valencia", "en-XA", "qps-ploc", "en-x-pirate", "fil", "yue-Hant", "gsw", "iw", "in"];
    assert.deepEqual([...offered, ...spelled].filter((tag) => !isLanguageTag(tag)), []);
  });

  it("refuses ordinary file names, short ones included", () => {
    const names = ["app", "web", "log", "map", "dev", "new1", "api", "src", "css", "xml", "main", "index", "manifest",
      "bin", "bug", "car", "ext", "man", "pro", "min", "new", "old", "rom", "rar", "del", "zip",
      "config", "package", "my-config", "app_en", "de-old", "fr.backup", "en@home", "en-x", "values", "tsconfig", ""];
    assert.deepEqual(names.filter((tag) => isLanguageTag(tag)), []);
  });
});
