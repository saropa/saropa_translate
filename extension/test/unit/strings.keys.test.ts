/*
 * Every string key the screens reference has an English string (the root cause of a raw key such as
 * "engines.blobs.trash_confirm" showing on a button). The English catalogs are dashboard/strings/*.en.json;
 * a key referenced in dashboard/js/screens or extension/src/screens that no catalog holds renders as itself.
 * Plural keys (`key.one` / `key.other`) count as present when either form exists. A key built at run time
 * (`"prefix." + x`, a template) is checked by its fixed prefix: some catalog key must start with it.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { DASHBOARD, EXTENSION } from "./helpers";

/** All .js / .ts files under a folder (the sources that reference keys). */
function sources(dir: string, exts: string[]): string[] {
  if (!fs.existsSync(dir)) {
    return [];
  }
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? sources(p, exts) : exts.some((x) => e.name.endsWith(x)) ? [p] : [];
  });
}

describe("string keys", () => {
  const dir = path.join(DASHBOARD, "strings");
  const keys = new Set<string>();
  for (const f of fs.readdirSync(dir).filter((n) => n.endsWith(".en.json"))) {
    Object.keys(JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"))).forEach((k) => keys.add(k));
  }
  // The first segment of every catalog key: only literals starting with one of these are string keys.
  const spaces = new Set([...keys].map((k) => k.split(".")[0]));
  const has = (k: string): boolean => keys.has(k) || keys.has(k + ".one") || keys.has(k + ".other");

  it("every referenced key (and every fixed key prefix) has an English string", () => {
    const files = [...sources(path.join(DASHBOARD, "js", "screens"), [".js"]), ...sources(path.join(EXTENSION, "src", "screens"), [".ts"])];
    assert.ok(files.length > 20, "found " + files.length + " source files");
    const missing: string[] = [];
    for (const file of files) {
      const text = fs.readFileSync(file, "utf8");
      // "ns.some.key" literals, optionally followed by a run-time part ("+" or "${").
      // Only literals handed to a lookup count: t("k"), tp("k"), or a `label:` / `key:` / `title:` / `text:` property.
      // Fold ids, op names and file names also look like dotted words, so they are not matched.
      for (const m of text.matchAll(/(?:\bt|\btp|\blabel|\bkey|\btitle|\bsay|\btext|\bdetail|\bword|\bfixText)\s*[(:]\s*["'`]([a-z][a-zA-Z0-9]*(?:\.[a-zA-Z0-9_]+)+)(\.?)(["'`]|\$\{)/g)) {
        const [, key, dot, end] = m;
        if (!spaces.has(key.split(".")[0])) {
          continue;
        }
        const dynamic = end === "${" || dot === ".";
        const ok = dynamic ? [...keys].some((k) => k.startsWith(key + ".")) : has(key);
        if (!ok) {
          missing.push(`${path.relative(path.dirname(EXTENSION), file)}: ${key}${dynamic ? ".*" : ""}`);
        }
      }
    }
    assert.deepEqual([...new Set(missing)].sort(), []);
  });
});
