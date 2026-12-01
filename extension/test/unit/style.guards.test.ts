/*
 * Style-guide guards (docs/UI_STYLE_GUIDE.md): rules that can be checked by reading the sources.
 *   - banned words (3.3) in screen strings;
 *   - no pop-up dialog, terminal or output panel (2.5, 2.6);
 *   - no time-estimate wording (6.2);
 *   - raw color values only in dashboard/css/tokens.css (5.1).
 *
 * Source files older than the screens still use some banned words; they are listed in the allow-list
 * below, which only ever shrinks. Everything else is checked in full, colors in every file.
 *
 * Isolation (repo rule 2): only repository files are read. Folders that other work packages add
 * (dashboard/strings, dashboard/js/screens) may be absent; the rules then have nothing to check there.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";
import * as ts from "typescript";

import { DASHBOARD, EXTENSION, REPO } from "./helpers";

/** The l10n generator, a plain script outside the compiled tree. */
const l10n = require(path.join(EXTENSION, "tools", "l10n.js")) as { collect(): Map<string, Set<string>> };

// ---- allow-lists (they only shrink) -------------------------------------------

/** Source files that existed before the rebuild; their strings are not checked for words. */
const OLD_SOURCES = new Set(["bridge.ts", "contract.ts", "daemonClient.ts", "extension.ts",
  "fallback.ts", "features.ts", "logFile.ts", "notifier.ts", "pageGate.ts", "paths.ts", "project.ts", "setup.ts",
  "sidebar.ts", "sidebarModel.ts", "statusBar.ts", "types.ts", "webviewHtml.ts"]);
/**
 * package.nls.json keys of the old manifest entries that use a banned word. "config." left the list
 * with settings UI plan step 6 (gap G10): the VS Code setting descriptions are now checked in full.
 */
const OLD_NLS_PREFIXES = ["command.", "extension.", "sidebar.", "view."];
/** Manifest keys of the new screen commands: always checked, although they share an old prefix. */
const NEW_NLS_KEYS = ["command.openScreen", "command.stopRun", "command.refreshScreen"];

// ---- readers -----------------------------------------------------------------

/** Every file under dir with one of the endings; nothing when dir does not exist. */
function filesUnder(dir: string, endings: string[]): string[] {
  if (!fs.existsSync(dir)) {
    return [];
  }
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      return filesUnder(full, endings);
    }
    return endings.some((e) => entry.name.endsWith(e)) ? [full] : [];
  });
}

const readJson = (file: string): Record<string, string> => JSON.parse(fs.readFileSync(file, "utf8"));
/** A path relative to the repository, with forward slashes, for messages and allow-lists. */
const rel = (file: string): string => path.relative(REPO, file).split(path.sep).join("/");

/** A script's code without its comments: the rules are about what runs, not about prose. */
function code(file: string): string {
  const source = ts.createSourceFile(file, fs.readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true,
    file.endsWith(".js") ? ts.ScriptKind.JS : ts.ScriptKind.TS);
  return ts.createPrinter({ removeComments: true }).printFile(source);
}

/** A stylesheet or page without its comments. */
const markup = (file: string): string => fs.readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->/g, "");

/** The screen string fragments (contract C-E), as [where, key, text]. */
function fragmentStrings(): [string, string, string][] {
  return filesUnder(path.join(DASHBOARD, "strings"), [".en.json"])
    .flatMap((f) => Object.entries(readJson(f)).map(([k, v]): [string, string, string] => [rel(f), k, v]));
}

// ---- banned words ------------------------------------------------------------

/** Style guide 3.3. Whole words, any case, with a plain plural. */
const BANNED = ["audit", "scan", "doctor", "hub", "registry", "register", "registered", "locale", "locale tag", "key",
  "text ID", "catalog", "resource", "ARB file", "bundle", "finding", "severity", "hard", "soft", "baseline",
  "provenance", "model tag", "quant", "Q4_K_M", "endpoint", "port", "daemon", "orphan host", "dry run", "purge",
  "levels", "blind_approved", "native_approved", "VRAM", "flag", "option", "argument", "exit code", "stdout"];
/**
 * Phrases the plan itself uses for an online service's key (7.2), which is not a text ID, the
 * opening of the owner's rating request, where "Finding" is the everyday verb, not a check result,
 * and a country flag (the picture beside a language, settings row A10), which is not a command-line
 * flag (guide 3.3 bans the command-line term only).
 */
const ALLOWED_PHRASES = [/\bservice keys?\b/gi, /\bAdd or Replace Key\b/g, /\bDelete Key\b/g,
  /\bFinding Saropa Translate helpful\?/g, /\bcountry flags?\b/gi];

/**
 * "Audit" is the owner's own name for a sidebar section (owner ruled and approved this one
 * exception): only that exact word, only as the section name in these two places.
 */
const SECTION_NAME = "Audit";
const SECTION_NAME_KEY = "kit.section.audit";
const SECTION_NAME_SOURCE = "screens/registry.ts";

/** The banned words in one text, placeholders such as {locale} left out. */
function bannedIn(text: string): string[] {
  let rest = text.replace(/\{[^}]*\}/g, " ");
  for (const phrase of ALLOWED_PHRASES) {
    rest = rest.replace(phrase, " ");
  }
  return BANNED.filter((word) => new RegExp(`(?<![A-Za-z0-9_])${word}(s|es)?(?![A-Za-z0-9_])`, "i").test(rest));
}

describe("banned words (style guide 3.3)", () => {
  it("the matcher takes whole words and plurals, not parts of words or placeholders", () => {
    assert.deepEqual(bannedIn("Run an audit of 3 locales"), ["audit", "locale"]);
    assert.deepEqual(bannedIn("Keyboard shortcuts, a report, {locale} text"), []);
    assert.deepEqual(bannedIn("Add or Replace Key for the service"), []);
    // Only that exact opening is let through; the noun is still caught.
    assert.deepEqual(bannedIn("Finding Saropa Translate helpful?"), []);
    assert.deepEqual(bannedIn("1 finding"), ["finding"]);
  });

  it("screen string fragments use plain words (keys with a .dev. part are developer-only)", () => {
    const bad = fragmentStrings().filter(([, key, text]) => !key.includes(".dev.")
      && !(key === SECTION_NAME_KEY && text === SECTION_NAME))
      .flatMap(([file, key, text]) => bannedIn(text).map((word) => `${file} ${key}: ${word}`));
    assert.deepEqual(bad, []);
  });

  it("extension strings used by any new source file use plain words", () => {
    const bad: string[] = [];
    for (const [message, files] of l10n.collect()) {
      // A text used only by the older files is not checked.
      const newFiles = [...files].filter((f) => !OLD_SOURCES.has(f));
      const sectionName = message === SECTION_NAME && newFiles.every((f) => f === SECTION_NAME_SOURCE);
      if (newFiles.length && !sectionName) {
        bad.push(...bannedIn(message).map((word) => `${newFiles.join(", ")}: "${message}": ${word}`));
      }
    }
    assert.deepEqual(bad, []);
  });

  it("the settings catalog's labels and (i) texts on everyone's screens use plain words (settings UI plan step 11)", () => {
    // The catalog is drawn on Settings, Engines, Overview, Problems and Translate; the fixture is pinned
    // to hub/settings/catalog.py by a Python test, so this reads the tool's own words without a process.
    const view = JSON.parse(fs.readFileSync(path.join(EXTENSION, "test", "fixtures", "screens", "settings.ok.json"), "utf8"));
    const devGroups = new Set(view.catalog.groups.filter((g: { developer: boolean }) => g.developer).map((g: { id: string }) => g.id));
    const texts: [string, string][] = [];
    for (const g of view.catalog.groups) {
      // Developer groups may use technical words (guide 3.3 allow-list).
      if (!g.developer) {
        texts.push([`group ${g.id}`, `${g.label} ${g.about}`]);
      }
    }
    for (const r of view.catalog.rows) {
      // Developer rows and rows of developer groups may use technical words too.
      if (!r.developer && !devGroups.has(r.group)) {
        texts.push([`row ${r.id}`, [r.label, r.about, r.read_only_reason, r.confirm].filter((x) => typeof x === "string").join(" ")]);
      }
    }
    assert.ok(texts.length > 100, String(texts.length));
    assert.deepEqual(texts.flatMap(([where, text]) => bannedIn(text).map((word) => `${where}: ${word}`)), []);
  });

  it("new manifest strings use plain words", () => {
    const nls = readJson(path.join(EXTENSION, "package.nls.json"));
    const bad = Object.entries(nls)
      .filter(([key]) => NEW_NLS_KEYS.includes(key) || !OLD_NLS_PREFIXES.some((p) => key.startsWith(p)))
      .flatMap(([key, text]) => bannedIn(text).map((word) => `${key}: ${word}`));
    assert.deepEqual(bad, []);
  });
});

// ---- no pop-ups, terminals or output panels ------------------------------------

describe("no pop-up dialog, terminal or output panel (style guide 2.5, 2.6)", () => {
  it("no source asks for a modal message, a terminal or an output channel", () => {
    const bad: string[] = [];
    for (const file of filesUnder(path.join(EXTENSION, "src"), [".ts"])) {
      const found = /\bmodal\s*:\s*(true|!0)|\bcreateTerminal\b|\bcreateOutputChannel\b/.exec(code(file));
      if (found) {
        bad.push(`${rel(file)}: ${found[0]}`);
      }
    }
    assert.deepEqual(bad, []);
  });

  it("there is one status bar item", () => {
    const sources = filesUnder(path.join(EXTENSION, "src"), [".ts"]).map(code).join("\n");
    assert.equal(sources.match(/createStatusBarItem/g)?.length, 1);
  });

  it("every file in the old-source allow-list still exists", () => {
    // A removed file must leave the list, so a new file of the same name is checked.
    assert.deepEqual([...OLD_SOURCES].filter((f) => !fs.existsSync(path.join(EXTENSION, "src", f))), []);
  });
});

// ---- no time estimates ---------------------------------------------------------

/** Wording that tells or hints how long something will still take. */
const ESTIMATE = /\bETA\b|\bremaining\b|\btime left\b|\b(seconds?|minutes?|hours?) (left|to go)\b|\bestimat(e|ed|es|ing)\b|\b(about|around) (\d+|\{[^}]*\}|a few) (seconds?|minutes?|hours?)\b/i;

describe("no time estimates (style guide 6.2)", () => {
  it("the matcher catches the usual wordings", () => {
    for (const text of ["ETA 3 min", "5 minutes left", "about {n} minutes", "Estimated time", "2 remaining"]) {
      assert.ok(ESTIMATE.test(text), text);
    }
    assert.ok(!ESTIMATE.test("Checked 2 minutes ago"));
  });

  it("no string shown to the user carries one", () => {
    const strings: [string, string, string][] = [
      ...fragmentStrings(),
      ...Object.entries(readJson(path.join(DASHBOARD, "strings.en.json")))
        .map(([k, v]): [string, string, string] => ["dashboard/strings.en.json", k, v]),
      ...Object.entries(readJson(path.join(EXTENSION, "package.nls.json")))
        .map(([k, v]): [string, string, string] => ["extension/package.nls.json", k, v]),
      ...[...l10n.collect().keys()].map((m): [string, string, string] => ["extension/src", m, m]),
    ];
    assert.deepEqual(strings.filter(([, , text]) => ESTIMATE.test(text)).map(([f, k]) => `${f}: ${k}`), []);
  });
});

// ---- colors only as tokens -------------------------------------------------------

/** A raw color: hex, rgb(), hsl(), or a color property given by name. */
const RAW_COLOR = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b|\brgba?\(|\bhsla?\(|(?:^|[;{\s"'])(?:color|background(?:-color)?|border-color|fill|stroke)\s*:\s*(?:white|black|red|green|blue|yellow|orange|gr[ae]y)\b/;

describe("raw colors only in tokens.css (style guide 5.1)", () => {
  it("the matcher catches hex, functions and names, not variables", () => {
    for (const text of ["a { color: #fff }", "x: rgba(0,0,0,.5)", "p { color: red; }"]) {
      assert.ok(RAW_COLOR.test(text), text);
    }
    assert.ok(!RAW_COLOR.test("a { color: var(--state-bad); }"));
  });

  it("no stylesheet, page or script has one", () => {
    const tokens = path.join(DASHBOARD, "css", "tokens.css");
    const bad: string[] = [];
    const look = (file: string, text: string) => {
      const found = RAW_COLOR.exec(text);
      if (found) {
        bad.push(`${rel(file)}: ${found[0].trim()}`);
      }
    };
    for (const file of filesUnder(DASHBOARD, [".css", ".html"])) {
      if (file !== tokens) {
        look(file, markup(file));
      }
    }
    for (const file of filesUnder(path.join(DASHBOARD, "js"), [".js"])) {
      look(file, code(file));
    }
    for (const file of filesUnder(path.join(EXTENSION, "src"), [".ts"])) {
      look(file, code(file));
    }
    assert.deepEqual(bad, []);
  });
});
