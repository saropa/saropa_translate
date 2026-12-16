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

/** The generator behind `npm run l10n`: the one reader of t() calls (a plain script, not compiled). */
const l10n = require(path.join(EXTENSION, "tools", "l10n.js")) as {
  sourceFiles(dir: string): string[];
  collect(): Map<string, Set<string>>;
  bundleText(messages: Iterable<string>): string;
  messagesIn(fileName: string, text: string): string[];
};

const API = fs.readFileSync(path.join(REPO, "scripts", ".shared", "daemon", "api.py"), "utf8");
// Every source, subfolders included: the screens and checks live in subfolders.
const SRC = l10n.sourceFiles(path.join(EXTENSION, "src")).map((f) => fs.readFileSync(f, "utf8")).join("\n");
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
  const used = [...l10n.collect().keys()];

  it("every t() text is in l10n/bundle.l10n.json, and the bundle has no stale entry", () => {
    assert.ok(used.length > 50);
    assert.deepEqual(used.filter((k) => !(k in BUNDLE)), []);
    assert.deepEqual(Object.keys(BUNDLE).filter((k) => !used.includes(k)), []);
  });

  it("the bundle is exactly what npm run l10n writes (English maps to itself, keys sorted)", () => {
    const file = fs.readFileSync(path.join(EXTENSION, "l10n", "bundle.l10n.json"), "utf8").replace(/\r\n/g, "\n");
    assert.equal(file, l10n.bundleText(used));
  });

  it("the generator reads calls, not comments, and joins split messages", () => {
    const sample = '// t("in a comment")\nt("a" + " b"); vscode.l10n.t("c", { n: 1 }); this.t(`d`); t(name); format("e");';
    assert.deepEqual(l10n.messagesIn("x.ts", sample), ["a b", "c", "d"]);
  });

  it("screen string fragments: keys carry their area, none repeats, no first person (contract C-E)", () => {
    const folder = path.join(REPO, "dashboard", "strings");
    // The folder comes with the first screen package.
    const files = fs.existsSync(folder) ? fs.readdirSync(folder).filter((f) => f.endsWith(".en.json")) : [];
    const seen = new Set(Object.keys(JSON.parse(fs.readFileSync(path.join(REPO, "dashboard", "strings.en.json"), "utf8"))));
    const bad: string[] = [];
    for (const file of files) {
      const area = file.split(".")[0];
      for (const [key, value] of Object.entries(JSON.parse(fs.readFileSync(path.join(folder, file), "utf8")))) {
        if (!key.startsWith(area + ".") || seen.has(key) || typeof value !== "string") {
          bad.push(`${file}: ${key}`);
        } else if (/\b(I|I'm|I've|me|my|we|our|us)\b/.test(value)) {
          bad.push(`${file}: ${key} (first person)`);
        }
        seen.add(key);
      }
    }
    assert.deepEqual(bad, []);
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
    // A probe with no usable drive (not Windows), so only the old defaults apply; the derived order is in paths.test.ts.
    const probe = { windows: false, checkout: null, savedOllamaModels: () => null, driveExists: () => false };
    assert.equal(dataRoot(" X ", { SAROPA_TRANSLATE_SETTINGS_DIR: "E", LOCALAPPDATA: "L" }, "H", probe), "X");
    assert.equal(dataRoot("", { SAROPA_TRANSLATE_SETTINGS_DIR: "E", LOCALAPPDATA: "L" }, "H", probe), "E");
    assert.equal(dataRoot("", { LOCALAPPDATA: "L" }, "H", probe), path.win32.join("L", "saropa-translate"));
    assert.equal(dataRoot("", {}, "H", probe), path.join("H", ".saropa-translate"));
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

describe("translation features (features.ts)", () => {
  it("translation features are on (owner ruling), and the palette hides every translation command behind the key", () => {
    assert.equal(TRANSLATION_FEATURES, true);
    // Only the entries behind the translation key count: other palette rules ("never", or a screen
    // command's own condition) are not about translation.
    const hidden = (JSON.parse(MANIFEST).contributes.menus.commandPalette as { command: string; when: string }[])
      .filter((h) => h.when.includes(TRANSLATION_CONTEXT));
    assert.deepEqual(hidden.map((h) => h.command), TRANSLATION_COMMANDS.map((n) => "saropaTranslate." + n));
    assert.deepEqual([...new Set(hidden.map((h) => h.when))], [TRANSLATION_CONTEXT]);
  });
});
