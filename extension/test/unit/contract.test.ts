/*
 * Drift and UI-rule checks (WS13): the extension's copies of the daemon API names match api.py;
 * every extension string is in the l10n bundle; every manifest string is in package.nls.json;
 * no first-person voice; paths follow the Python core's rules.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { ACTIONS, NEVER_ECHOED, TOKEN_HEADER, VIEWS } from "../../src/contract";
import { TRANSLATION_COMMANDS, TRANSLATION_CONTEXT, TRANSLATION_FEATURES } from "../../src/features";
import { dataRoot, repoRoot, sessionFile, suggestedRepo } from "../../src/paths";
import { EXTENSION, REPO, data } from "./helpers";

const API = fs.readFileSync(path.join(REPO, "scripts", ".shared", "daemon", "api.py"), "utf8");
const SRC = fs.readdirSync(path.join(EXTENSION, "src")).filter((f) => f.endsWith(".ts"))
  .map((f) => fs.readFileSync(path.join(EXTENSION, "src", f), "utf8")).join("\n");
const BUNDLE = JSON.parse(fs.readFileSync(path.join(EXTENSION, "l10n", "bundle.l10n.json"), "utf8"));
const NLS = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.nls.json"), "utf8"));
const MANIFEST = fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8");

describe("daemon API copy matches daemon/api.py", () => {
  it("action kinds and required fields", () => {
    const block = /ACTIONS: dict\[str, tuple\[str, \.\.\.\]\] = \{([\s\S]*?)\n\}/.exec(API)![1];
    const fromPy: Record<string, string[]> = {};
    for (const m of block.matchAll(/"([a-z_.]+)": \(([^)]*)\)/g)) {
      fromPy[m[1]] = [...m[2].matchAll(/"([a-z_]+)"/g)].map((x) => x[1]);
    }
    assert.deepEqual(Object.fromEntries(Object.entries(ACTIONS).map(([k, v]) => [k, [...v]])), fromPy);
  });

  it("views (and data.js agrees)", () => {
    const views = [.../VIEWS = \(([^)]*)\)/.exec(API)![1].matchAll(/"([a-z]+)"/g)].map((m) => m[1]);
    assert.deepEqual([...VIEWS], views);
    assert.deepEqual([...data.VIEWS], views);
  });

  it("token header and never-echoed fields", () => {
    assert.ok(API.includes(`TOKEN_HEADER = "${TOKEN_HEADER}"`));
    assert.ok(API.includes(`NEVER_ECHOED = ("${NEVER_ECHOED[0]}",)`));
  });
});

describe("strings (UI rules)", () => {
  const used = [...SRC.matchAll(/\bt\(\s*"((?:[^"\\]|\\.)*)"/g)].map((m) => JSON.parse(`"${m[1]}"`) as string);

  it("every t() text is in l10n/bundle.l10n.json, and the bundle has no stale entry", () => {
    assert.ok(used.length > 50);
    assert.deepEqual(used.filter((k) => !(k in BUNDLE)), []);
    assert.deepEqual(Object.keys(BUNDLE).filter((k) => !used.includes(k)), []);
  });

  it("every %key% in the manifest is in package.nls.json, and none is unused", () => {
    const keys = [...MANIFEST.matchAll(/"%([a-zA-Z0-9_.]+)%"/g)].map((m) => m[1]);
    assert.deepEqual(keys.filter((k) => !(k in NLS)), []);
    assert.deepEqual(Object.keys(NLS).filter((k) => !keys.includes(k)), []);
  });

  it("no first-person voice in any user-facing text", () => {
    const texts = Object.keys(BUNDLE).concat(Object.values(NLS) as string[]);
    assert.deepEqual(texts.filter((s) => /\b(I|I'm|I've|me|my|we|our|us)\b/.test(s)), []);
  });

  it("no message passed to a VS Code notification is a bare literal outside t()", () => {
    assert.deepEqual([...SRC.matchAll(/show(?:Error|Warning|Information)Message\(\s*"/g)], []);
  });
});

describe("paths follow hub/settings/paths.py", () => {
  it("explicit, then the override variable, then LOCALAPPDATA, then home", () => {
    assert.equal(dataRoot(" X ", { SAROPA_TRANSLATE_SETTINGS_DIR: "E", LOCALAPPDATA: "L" }, "H"), "X");
    assert.equal(dataRoot("", { SAROPA_TRANSLATE_SETTINGS_DIR: "E", LOCALAPPDATA: "L" }, "H"), "E");
    assert.equal(dataRoot("", { LOCALAPPDATA: "L" }, "H"), path.join("L", "saropa-translate"));
    assert.equal(dataRoot("", {}, "H"), path.join("H", ".saropa-translate"));
    assert.equal(sessionFile("D"), path.join("D", "daemon", "session.json"));
  });

  it("the repository is the checkout the extension runs from, else the setting; never a workspace by itself", () => {
    const good = path.resolve("W2");
    const has = (f: string) => f === path.join(good, "scripts", "translate.py")
      || f === path.join(good, "dashboard", "index.html");
    assert.equal(repoRoot(good, "x", has), good);
    // Owner F5 report: a run from source uses its own checkout even when the saved setting is wrong.
    assert.equal(repoRoot(path.resolve("W1"), path.join(good, "extension"), has), good);
    assert.equal(repoRoot("W2", "x", has), null);
    assert.equal(repoRoot("", path.resolve("installed", "ext"), has), null);
    assert.equal(repoRoot("", path.join(REPO, "extension"), fs.existsSync), REPO);
    // An open workspace folder is only the picker's starting point.
    assert.equal(suggestedRepo([path.resolve("W1"), good], has), good);
    assert.equal(suggestedRepo([], has), null);
  });
});

describe("report-only build (features.ts)", () => {
  it("translation features are off, and the palette hides every translation command behind the key", () => {
    assert.equal(TRANSLATION_FEATURES, false);
    // Entries that are never in the palette (the overflow-only project switch) are not translation commands.
    const hidden = (JSON.parse(MANIFEST).contributes.menus.commandPalette as { command: string; when: string }[])
      .filter((h) => h.when !== "false");
    assert.deepEqual(hidden.map((h) => h.command), TRANSLATION_COMMANDS.map((n) => "saropaTranslate." + n));
    assert.deepEqual([...new Set(hidden.map((h) => h.when))], [TRANSLATION_CONTEXT]);
  });
});
