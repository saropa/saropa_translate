/*
 * Style-guide guards (docs/UI_STYLE_GUIDE.md): rules that can be checked by reading the sources.
 *   - banned words (3.3) in screen strings;
 *   - no pop-up dialog, terminal or output panel (2.5, 2.6);
 *   - no time-estimate wording (6.2);
 *   - raw color values only in dashboard/css/tokens.css (5.1);
 *   - button looks: action buttons are the blue .btn (grey .btn-secondary for non-primary actions, text-only
 *     .btn-link for inline Show details), list-like controls are the native .pick / .list-btn, icon-only buttons
 *     the native toolbar .tool-btn, one shared rule per look, no raw hex (5.2); Cancel/Dismiss/Back-type
 *     buttons are secondary; one blue primary per card; the safe fix of a warning is blue;
 *   - status (5.4): one marker per fact, so a status is a plain icon and word (no pill edge), the tab badge has
 *     no status color, and no screen draws the allow/disallow line once changes are allowed.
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

/**
 * The text of one named function in a script's code, from "function name(" to its closing brace, by
 * counting braces; "" when there is none. Lets a guard look at one kit function and nothing else.
 */
function functionBody(text: string, name: string): string {
  const start = text.indexOf(`function ${name}(`);
  // No such function: the caller's assert names what is missing.
  if (start < 0) { return ""; }
  const open = text.indexOf("{", text.indexOf(")", start));
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    // Braces inside strings are not counted apart; the kit functions read here have none unbalanced.
    if (text[i] === "{") { depth += 1; }
    else if (text[i] === "}") { depth -= 1; if (depth === 0) { return text.slice(start, i + 1); } }
  }
  return "";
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
const BANNED = ["audit", "scan", "scanned", "scanning", "doctor", "hub", "registry", "register", "registered", "locale", "locale tag", "key",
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
    // The verb forms are listed on their own: "scan" with a plural ending did not match them.
    assert.deepEqual(bannedIn("Scanning the drives, scanned just now"), ["scanned", "scanning"]);
    assert.deepEqual(bannedIn("Add or Replace Key for the service"), []);
    // Only that exact opening is let through; the noun is still caught.
    assert.deepEqual(bannedIn("Finding Saropa Translate helpful?"), []);
    assert.deepEqual(bannedIn("1 finding"), ["finding"]);
  });

  it("screen string fragments use plain words (keys with a .dev. part are developer-only)", () => {
    // The "Audit" section-name exception is gone: the section is called Check (UI plan 4.1), so no
    // screen string may hold a banned word.
    const bad = fragmentStrings().filter(([, key]) => !key.includes(".dev."))
      .flatMap(([file, key, text]) => bannedIn(text).map((word) => `${file} ${key}: ${word}`));
    assert.deepEqual(bad, []);
  });

  it("extension strings used by any new source file use plain words", () => {
    const bad: string[] = [];
    for (const [message, files] of l10n.collect()) {
      // A text used only by the older files is not checked.
      const newFiles = [...files].filter((f) => !OLD_SOURCES.has(f));
      if (newFiles.length) {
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
  it("no source asks for a modal message or a terminal", () => {
    const bad: string[] = [];
    for (const file of filesUnder(path.join(EXTENSION, "src"), [".ts"])) {
      const found = /\bmodal\s*:\s*(true|!0)|\bcreateTerminal\b/.exec(code(file));
      if (found) {
        bad.push(`${rel(file)}: ${found[0]}`);
      }
    }
    assert.deepEqual(bad, []);
  });

  it("there is one output channel, the extension's log channel (style guide 2.6, owner ruling)", () => {
    // Owner ruling ("No output window"): one log channel takes diagnostics and live run output; no second one.
    const uses = filesUnder(path.join(EXTENSION, "src"), [".ts"])
      .flatMap((file) => (code(file).match(/\bcreateOutputChannel\([^)]*\)/g) || []).map((m) => `${rel(file)}: ${m}`));
    assert.equal(uses.length, 1, uses.join("\n"));
    assert.ok(uses[0].includes("extension.ts") && uses[0].includes("log: true"), uses[0]);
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

// ---- no vague time estimates -----------------------------------------------------

/**
 * Wording that tells or hints how long something will still take. The one allowed estimate is the run
 * bar's measured end of a translation run, said as a clock time ("ends about 4:12 PM"), which this
 * matcher leaves alone (style guide 6.2).
 */
const ESTIMATE = /\bETA\b|\bremaining\b|\btime left\b|\b(seconds?|minutes?|hours?) (left|to go)\b|\bestimat(e|ed|es|ing)\b|\b(about|around) (\d+|\{[^}]*\}|a few) (seconds?|minutes?|hours?)\b/i;

describe("no vague time estimates (style guide 6.2)", () => {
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

// ---- button looks (style guide 5.2) --------------------------------------------

/**
 * ARIA widgets that are not buttons: a tab, a switch and a menu item announce themselves as such, so
 * they keep their own widget look. Every other <button> carries one of the four base classes below.
 */
const WIDGET_ROLES = ["tab", "switch", "menuitem"];

/**
 * Class names that used to be a second action look; .btn-primary (marker), .btn-secondary (grey), .btn-link (text only,
 * a toggle or navigation) and .btn-text-action (the same text look for a row button that runs an op) are the only kinds
 * beside the blue .btn itself.
 */
const BANNED_VARIANTS = /\.(?:btn-(?!(?:primary|secondary|link|text-action)(?![\w-]))[\w-]+|icon-btn|[\w-]*ghost[\w-]*)(?![\w-])/;

/**
 * Layout classes and the ONE base class each must be built on: an action button is the blue .btn, a
 * toggle-like choice is the native .pick, a list item is the native .list-btn (an icon-only button is the
 * native toolbar .tool-btn, plan 5.2). Their own rules may place the control (size, gap, alignment) but may
 * not recolor it: no background, color or border declarations.
 */
const BASE_OF: Record<string, "btn" | "pick" | "list-btn" | "tool-btn"> = {
  "kit-chip": "pick", "translate-segment": "pick", "progress-key": "pick",
  "is-row": "list-btn", "kit-group-toggle": "list-btn", "kit-filter-remove": "list-btn"
};
const BUTTON_LAYOUT_CLASSES = Object.keys(BASE_OF);

/** Declarations that would give a button its own look. */
const LOOK_DECLARATION = /(?:^|;)\s*(?:background(?:-color)?|color|border(?:-color|-style)?)\s*:/;

/** The fills a .btn rule may use: the primary-button tokens (shared tokens or the VS Code variables behind them). */
const PRIMARY_FILL = /^var\(--(?:accent|accent-hover|color-accent|vscode-button-background|vscode-button-hoverBackground)\b/;
/** The fills .btn-secondary may use: the VS Code secondary-button tokens. */
const SECONDARY_FILL = /^var\(--(?:button2-bg|button2-hover)\b/;
/** The text color .btn-link may use: the theme's link tokens. */
const LINK_COLOR = /^var\(--screen-link(?:-active)?\)/;
/** The fills a native .pick or .list-btn may use: transparent or the list, option and hover tokens, never the button fill. */
const NATIVE_FILL = /^(?:transparent|var\(--(?:screen-hover|toggle-on-bg|list-active-bg)\b)/;
/** The fills the toolbar icon look may use: none, or VS Code's toolbar hover and active backgrounds (plan 5.2). */
const TOOLBAR_FILL = /^(?:transparent|var\(--toolbar-(?:hover|active)-bg\))/;

/** One CSS rule: selector list and declarations (comments already stripped; innermost blocks only). */
type CssRule = { selectors: string[]; body: string };

/** The rules of a stylesheet text with its comments already removed. */
function cssRulesOf(text: string): CssRule[] {
  const rules: CssRule[] = [];
  for (const found of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    rules.push({ selectors: found[1].split(",").map((s) => s.trim()).filter(Boolean), body: found[2] });
  }
  return rules;
}

/** The last compound selector of one selector ("a .b.c:hover" gives ".b.c:hover"). */
const lastCompound = (selector: string): string => selector.split(/[\s>+~]+/).filter(Boolean).pop() || "";

/** The background fill a rule body declares, or null. */
const fillOf = (body: string): string | null => {
  const fill = /(?:^|;)\s*background(?:-color)?\s*:\s*([^;]+)/.exec(body);
  return fill ? fill[1].trim() : null;
};

/** Problems of one stylesheet's rules against the button-look rules; empty when it is clean. */
function buttonCssProblems(file: string, rules: CssRule[]): string[] {
  const bad: string[] = [];
  for (const rule of rules) {
    for (const selector of rule.selectors) {
      const where = `${file}: ${selector}`;
      const last = lastCompound(selector);
      const focusOnly = /:focus/.test(last);
      // A second action look under any name.
      if (BANNED_VARIANTS.test(selector)) {
        bad.push(`${where} is a non-primary button variant`);
      }
      // Toolkit buttons and form-style buttons bring their own look.
      if (/vscode-button|input\[type=["']?(?:button|submit)|\[role=["']?button/.test(selector)) {
        bad.push(`${where} styles a button other than the shared classes`);
      }
      // A bare <button> rule that recolors (a focus ring carries no fill and is fine).
      if (/^button(?![\w-])/.test(last) && !focusOnly && LOOK_DECLARATION.test(rule.body)) {
        bad.push(`${where} gives every <button> its own look`);
      }
      // A layout class may not recolor its base class.
      if (BUTTON_LAYOUT_CLASSES.some((c) => new RegExp(`\\.${c}(?![\\w-])(?::[\\w-]+)*$`).test(last))
        && !focusOnly && LOOK_DECLARATION.test(rule.body)) {
        bad.push(`${where} recolors its base class (layout only)`);
      }
      const fill = fillOf(rule.body);
      // The .btn itself may only be filled from the primary button tokens.
      if (/^\.btn(?::[\w-]+)*$/.test(last) && !/:disabled/.test(last) && fill && !PRIMARY_FILL.test(fill)) {
        bad.push(`${where} fills a button with ${fill}, not the primary tokens`);
      }
      // The one grey look uses the secondary tokens only.
      if (/^\.btn-secondary(?::[\w-]+)*$/.test(last) && fill && !SECONDARY_FILL.test(fill)) {
        bad.push(`${where} fills the secondary button with ${fill}, not the secondary tokens`);
      }
      // The link look is text only: transparent fill, and the theme's link color for its text.
      if (/^\.btn-(?:link|text-action)(?::[\w-]+)*$/.test(last)) {
        if (fill && fill !== "transparent") {
          bad.push(`${where} fills a link button with ${fill}; a link is text only`);
        }
        const color = /(?:^|;)\s*color\s*:\s*([^;]+)/.exec(rule.body);
        if (color && !LINK_COLOR.test(color[1].trim())) {
          bad.push(`${where} colors a link button ${color[1].trim()}, not the link tokens`);
        }
      }
      // The native looks never take the blue button fill.
      if (/^\.(?:pick|list-btn)(?:\.[\w-]+|:[\w-]+(?:\([^)]*\))?)*$/.test(last) && fill && !NATIVE_FILL.test(fill)) {
        bad.push(`${where} fills a native control with ${fill}, not a list or option token`);
      }
      // The toolbar icon look is unfilled; only the toolbar hover and press backgrounds may show (plan 5.2).
      if (/^\.tool-btn(?:\.[\w-]+|:[\w-]+(?:\([^)]*\))?)*$/.test(last) && fill && !TOOLBAR_FILL.test(fill)) {
        bad.push(`${where} fills a toolbar icon button with ${fill}, not the toolbar tokens`);
      }
    }
  }
  return bad;
}

/** True when the class attribute text of a call carries `cls` as a whole token. */
const hasToken = (props: string, cls: string): boolean => new RegExp(`(?:^|["\\s])${cls}(?=["\\s])`).test(props);

/** Every button-building spot of one script or page text that is not a shared class; empty when clean. */
function buttonMarkupProblems(name: string, text: string): string[] {
  const bad: string[] = [];
  // el("button", { ... }) in the screens and the legacy dashboard.
  for (const call of text.matchAll(/el\(\s*"button"\s*,\s*\{([^}]*)/g)) {
    const props = call[1];
    const role = /role\s*:\s*"([a-z]+)"/.exec(props);
    if (role && WIDGET_ROLES.includes(role[1])) { continue; }
    if (role) {
      bad.push(`${name}: a <button> with role ${role[1]}, which is not a widget role`);
      continue;
    }
    if (!/class\s*:\s*(?:(?:kit\.)?names\(\s*)?"(?:btn|pick|list-btn|tool-btn)[\s"]/.test(props)) {
      bad.push(`${name}: a <button> without a shared base class (btn, pick, list-btn or tool-btn): ${props.slice(0, 70).trim()}`);
    }
    // A layout class must sit on its own base: a chip on .pick, a row on .list-btn.
    for (const [layout, base] of Object.entries(BASE_OF)) {
      if (hasToken(props, layout) && !hasToken(props, base)) {
        bad.push(`${name}: .${layout} must be built on .${base}`);
      }
    }
    // Action and native looks never mix on one element.
    if (hasToken(props, "btn") && (hasToken(props, "pick") || hasToken(props, "list-btn") || hasToken(props, "tool-btn"))) {
      bad.push(`${name}: a <button> mixes the blue .btn with a native look`);
    }
    if (/\bstyle\s*:/.test(props)) { bad.push(`${name}: an inline-styled <button>`); }
  }
  // A button chosen through a variable (the ring) is the chrome-free ring, never a .btn.
  for (const ring of text.matchAll(/el\(tag,\s*\{([^}]*)/g)) {
    if (/"button"/.test(ring[1]) && (!/"kit-ring"/.test(ring[1]) || hasToken(ring[1], "btn"))) {
      bad.push(`${name}: a button chosen by variable must be the chrome-free .kit-ring`);
    }
  }
  // Markup strings, role=button, input buttons, toolkit elements and the old variant class names.
  for (const tag of text.matchAll(/<button\b([^>]*)>/g)) {
    if (!/class\s*=\s*["'][^"']*\b(?:btn|pick|list-btn|tool-btn)\b/.test(tag[1]) && !WIDGET_ROLES.some((r) => tag[1].includes(`role="${r}"`))) {
      bad.push(`${name}: a <button> in markup without a shared base class`);
    }
    if (/\bstyle\s*=/.test(tag[1])) { bad.push(`${name}: an inline-styled <button> in markup`); }
  }
  if (/role\s*[:=]\s*\\?["']button\\?["']/.test(text)) { bad.push(`${name}: role=button (use a <button class="btn">)`); }
  if (/<input\b[^>]*type\s*=\s*["'](?:button|submit)["']/.test(text)) { bad.push(`${name}: an input button`); }
  if (/<vscode-button|webview-ui-toolkit/.test(text)) { bad.push(`${name}: a webview-ui-toolkit button`); }
  if (/["'](?:icon-btn|btn-danger|btn-ghost)["' ]/.test(text)) {
    bad.push(`${name}: names a removed button variant class`);
  }
  return bad;
}

describe("button looks (style guide 5.2)", () => {
  it("the CSS matcher catches a second look, and passes the shared ones", () => {
    const check = (css: string) => buttonCssProblems("x.css", cssRulesOf(css));
    assert.ok(check(".icon-btn { width: 22px; }").length > 0);
    assert.ok(check("button { background: grey; }").length > 0);
    assert.ok(check(".is-row { background: red; }").length > 0);
    assert.ok(check(".kit-chip { border: 1px solid; }").length > 0);
    assert.ok(check(".btn { background: var(--screen-hover); }").length > 0);
    assert.ok(check(".btn-secondary { background: var(--accent); }").length > 0);
    // A link button with a fill or a non-link text color is a second blue/grey button, not a link.
    assert.ok(check(".btn-link { background: var(--accent); }").length > 0);
    assert.ok(check(".btn-link { color: var(--accent-fg); }").length > 0);
    assert.deepEqual(check(".btn-link { background: transparent; color: var(--screen-link); } .btn-link:hover:enabled { background: transparent; color: var(--screen-link-active); }"), []);
    assert.ok(check(".pick.is-on { background: var(--accent); }").length > 0);
    assert.ok(check(".list-btn { background: var(--accent-hover); }").length > 0);
    assert.deepEqual(check(".btn { background: var(--accent); } .btn:hover:enabled { background: var(--accent-hover); } .is-row { width: 100%; }"), []);
    assert.deepEqual(check(".btn-secondary { background: var(--button2-bg); } .btn-secondary:hover:enabled { background: var(--button2-hover); }"), []);
    assert.deepEqual(check(".pick { background: transparent; } .pick.is-on { background: var(--toggle-on-bg); } .list-btn.is-picked { background: var(--list-active-bg); }"), []);
    assert.deepEqual(check(".btn-primary { } :is(button, input):focus-visible { outline-offset: 2px; }"), []);
    // The toolbar icon look: unfilled, with only the toolbar hover and press backgrounds (plan 5.2).
    assert.deepEqual(check(".tool-btn { background: transparent; } .tool-btn:hover:enabled { background: var(--toolbar-hover-bg); } .tool-btn:active:enabled { background: var(--toolbar-active-bg); }"), []);
    assert.ok(check(".tool-btn { background: var(--accent); }").length > 0);
    assert.ok(check(".tool-btn:hover:enabled { background: var(--button2-bg); }").length > 0);
  });

  it("the markup matcher catches an unstyled or mixed button, and passes the shared ones", () => {
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: "chip" })').length > 0);
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", role: "button" })').length > 0);
    assert.ok(buttonMarkupProblems("x", '<button class="x">a</button>').length > 0);
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: "btn", style: "x" })').length > 0);
    // A chip on the blue button, a row on the pick look, and a mix are all wrong.
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: "btn kit-chip" })').length > 0);
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: names("pick", "is-row") })').length > 0);
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: "btn pick" })').length > 0);
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: "list-btn kit-chip" })').length > 0);
    assert.ok(buttonMarkupProblems("x", 'el(tag, { class: names("kit-ring", s.onClick && "btn"), type: "button" }, "button")').length > 0);
    assert.deepEqual(buttonMarkupProblems("x", 'el("button", { type: "button", class: "pick kit-chip", dataset: {} })'), []);
    assert.deepEqual(buttonMarkupProblems("x", 'el("button", { type: "button", class: kit.names("list-btn", "is-row") })'), []);
    assert.deepEqual(buttonMarkupProblems("x", 'el("button", { type: "button", class: names("tool-btn", "is-icon") })'), []);
    // An icon button is the toolbar look OR the blue button, never both.
    assert.ok(buttonMarkupProblems("x", 'el("button", { type: "button", class: names("btn", "tool-btn") })').length > 0);
    assert.deepEqual(buttonMarkupProblems("x", 'el("button", { type: "button", role: "tab", class: "screen-tab" })'), []);
  });

  it("no stylesheet defines a button look other than .btn, .btn-secondary, .pick and .list-btn", () => {
    const files = filesUnder(path.join(DASHBOARD, "css"), [".css"]);
    assert.ok(files.length > 0, "stylesheets found");
    const bad = files.flatMap((file) => buttonCssProblems(rel(file), cssRulesOf(markup(file))));
    assert.deepEqual(bad, []);
  });

  it("each secondary and native look has exactly one shared rule across all stylesheets", () => {
    const rules = filesUnder(path.join(DASHBOARD, "css"), [".css"]).flatMap((file) => cssRulesOf(markup(file)));
    // The base rule of a look: its class alone as a selector, declaring a fill or a border.
    for (const cls of [".btn-secondary", ".btn-link", ".pick", ".list-btn", ".tool-btn"]) {
      const bases = rules.filter((r) => r.selectors.includes(cls) && /(?:^|;)\s*(?:background|border)\s*:/.test(r.body));
      assert.equal(bases.length, 1, `${cls} base rules`);
    }
  });

  it("the clickable ring has no button chrome", () => {
    const rules = filesUnder(path.join(DASHBOARD, "css"), [".css"]).flatMap((file) => cssRulesOf(markup(file)));
    const ring = rules.filter((r) => r.selectors.some((s) => /^\.kit-ring(?:\.is-button)?(?::[\w-]+)*$/.test(s)));
    assert.ok(ring.length > 0, "ring rules found");
    // Transparent only; a hover or fill would make it a button look.
    for (const r of ring) {
      const fill = fillOf(r.body);
      assert.ok(!fill || fill === "transparent", `ring fill ${fill}`);
    }
    assert.ok(!ring.some((r) => r.selectors.some((s) => /:hover/.test(s))), "ring has no hover chrome");
  });

  it("kit.button maps kind secondary to .btn-secondary and primary to .btn-primary", () => {
    const kit = code(path.join(DASHBOARD, "js", "screens", "kit.js"));
    assert.ok(/kind === "primary" && "btn-primary"/.test(kit));
    assert.ok(/kind === "secondary" && "btn-secondary"/.test(kit));
    // The link kind is the text-only look, never a blue button (it used to render as one by accident).
    assert.ok(/kind === "link" && "btn-link"/.test(kit));
    // The text-action kind is the same text-only look for a row button that runs an op, so it needs its own class.
    assert.ok(/kind === "text-action" && "btn-text-action"/.test(kit));
  });

  // Plan 5.2 (item 4): "...", (i), x and Refresh read as alerts when they were the filled blue .btn.
  it("kit.iconButton is the toolbar look: .tool-btn, never the blue .btn", () => {
    const kit = code(path.join(DASHBOARD, "js", "screens", "kit.js"));
    const body = functionBody(kit, "iconButton");
    assert.ok(body, "kit.iconButton found");
    assert.ok(/names\("tool-btn"/.test(body), "iconButton builds on .tool-btn");
    assert.ok(!/names\("btn"/.test(body), "iconButton is not the blue .btn");
    // The look reads the VS Code toolbar variables through tokens.css (no raw colors, no button fill).
    const tokens = fs.readFileSync(path.join(DASHBOARD, "css", "tokens.css"), "utf8");
    assert.ok(/--toolbar-icon-fg:\s*var\(--vscode-icon-foreground\b/.test(tokens));
    assert.ok(/--toolbar-hover-bg:\s*var\(--vscode-toolbar-hoverBackground\b/.test(tokens));
  });

  // UX redesign 5.2 (replaces the plan 5.1 ruling that every warning's fix is blue): one blue button per tab, so the
  // fix beside a warning is gray unless its caller names it the tab's one forward step.
  it("kit.fixButton, the fix beside a warning or failure, is gray unless its caller passes a kind", () => {
    const kit = code(path.join(DASHBOARD, "js", "screens", "kit.js"));
    const body = functionBody(kit, "fixButton");
    assert.ok(body, "kit.fixButton found");
    assert.ok(/const look = kind \|\| "secondary";/.test(body), "the default kind is secondary");
    const kinds = [...body.matchAll(/\bbutton\(\{[^]*?kind:\s*(\w+)/g)].map((m) => m[1]);
    assert.deepEqual(kinds, ["look", "look"]);
  });

  /**
   * UX redesign 5.2: one blue button per tab. The blue "action" kind (no primary marker) is allowed only where the tab
   * shows no other blue button. Each place is listed with why; a new blue "action" button fails here until it is
   * checked against its tab and listed, so a second blue button cannot slip in unseen.
   */
  const BLUE_ACTION_PLACES: Record<string, number> = {
    // The first unmet step's fix in the home's blocked-step list (later steps are text links).
    "dashboard/js/screens/tabs/translate.js": 1,
    // Try Again on Settings' background card, shown only while the helper failed.
    "dashboard/js/screens/tabs/settings.js": 1,
    // A problem row's lead action, inside its li.kit-row, which buttons.css draws as text, never blue.
    "dashboard/js/screens/tabs/problems.js": 1,
  };

  it("the blue action kind is used only in the listed places that hold a tab's one blue button", () => {
    const found: Record<string, number> = {};
    // Every tab script and the frame (the run bar and the header are drawn on every tab).
    const files = [...filesUnder(path.join(DASHBOARD, "js", "screens", "tabs"), [".js"]),
      path.join(DASHBOARD, "js", "screens", "frame.js")];
    for (const file of files) {
      const n = (code(file).match(/\?\s*"action"\s*:|kind:\s*"action"|,\s*"action"\s*\)/g) || []).length;
      // Only files that use the kind are listed, so the table names every place.
      if (n) {
        found[rel(file)] = n;
      }
    }
    assert.deepEqual(found, BLUE_ACTION_PLACES);
  });

  it("the link look is text only: transparent, link-colored, no fill anywhere", () => {
    const rules = filesUnder(path.join(DASHBOARD, "css"), [".css"]).flatMap((file) => cssRulesOf(markup(file)));
    const link = rules.filter((r) => r.selectors.includes(".btn-link"));
    assert.ok(link.length > 0, "a .btn-link rule exists");
    const base = link.find((r) => fillOf(r.body));
    assert.equal(fillOf(base ? base.body : ""), "transparent");
    assert.ok(base && /(?:^|;)\s*color\s*:\s*var\(--screen-link\)/.test(base.body), "link text uses the link token");
    // The text-action look is the very same rule (one copy), so it can never drift from the link look.
    assert.ok(base!.selectors.includes(".btn-text-action"), "the text-action class shares the link rule");
  });

  it("the standalone page and the screens load the one shared button stylesheet", () => {
    for (const page of ["index.html", "screens.html"]) {
      assert.ok(/href="css\/buttons\.css"/.test(fs.readFileSync(path.join(DASHBOARD, page), "utf8")), page);
    }
    // No other sheet restates the blue .btn fill: buttons.css is the one copy (layout-only .btn rules are fine).
    const fills = filesUnder(path.join(DASHBOARD, "css"), [".css"]).filter((file) => path.basename(file) !== "buttons.css")
      .flatMap((file) => cssRulesOf(markup(file)).filter((r) => r.selectors.some((x) => /(?:^|[\s>])\.btn(?::[\w-]+)*$/.test(x)) && fillOf(r.body))
        .map(() => rel(file)));
    assert.deepEqual(fills, []);
  });

  /** The balanced text from an opening bracket at `start` to its match; "" when unbalanced. */
  const balanced = (text: string, start: number): string => {
    const pairs: Record<string, string> = { "{": "}", "[": "]", "(": ")" };
    const stack: string[] = [];
    for (let i = start; i < text.length; i++) {
      const c = text[i];
      if (pairs[c]) { stack.push(pairs[c]); }
      else if (stack.length && c === stack[stack.length - 1]) {
        stack.pop();
        if (!stack.length) { return text.slice(start, i + 1); }
      }
    }
    return "";
  };

  /** Every kit.button({...}) call of a script: its label key (when literal) and its kind (null = default secondary). */
  const kitButtons = (text: string): { key: string | null; kind: string | null; call: string }[] =>
    [...text.matchAll(/\bbutton\(\{/g)].map((m) => {
      const call = balanced(text, m.index! + m[0].length - 1);
      // The label's own text keys: a ternary label (show or hide) names two, so all of them are joined.
      const labelPart = /\blabel:([\s\S]*?)(?:,\s*\n?\s*(?:kind|busyOnClick|onClick|icon|title|ariaLabel|disabled)\s*:|$)/.exec(call);
      const keys = labelPart ? [...labelPart[1].matchAll(/\btp?\(\s*(?:[^"()]*\?\s*)?"([^"]+)"(?:\s*:\s*"([^"]+)")?/g)].flatMap((k) => [k[1], k[2]]).filter(Boolean) : [];
      const kind = /\bkind:\s*"([\w-]+)"/.exec(call);
      return { key: keys.length ? keys.join(" ") : null, kind: kind ? kind[1] : null, call };
    });

  /** Label keys of the choices that decline, close or go back: always the grey secondary, never blue or a link. */
  const DECLINE_KEY = /(?:^|[._\s])(?:cancel|dismiss|back|skip|not_now|keep)(?:$|[._\s])/;
  /**
   * Label keys that may be a text-only link: an inline show/hide, more/fewer or "learn more" style toggle, or
   * an inline count that opens the place it names (style guide 5.2, UI plan 4.6: Overview's cause counts and
   * its headline's language count).
   */
  // kit.explain is the shared toggle that opens a setting's explanation inline (style guide 5.2).
  const LINK_KEY = /(?:show|hide|more|fewer|learn|details|open_review|kit\.explain|overview\.row\.cause|overview\.headline\.lang_link)/;
  /**
   * A navigation link (style guide 5.2, UX redesign 7.5 / W10): a step that only opens another tab or editor is a
   * text link so the tab's one blue button acts on its own list. Its labels are computed counts ("Fix 3 Texts in
   * Problems"), so it is told apart by its marks, not its key: the arrow-right icon that says "goes elsewhere" and
   * busyOnClick: false, because nothing runs from the click. A link without both marks still has to be a toggle.
   */
  const isNavLink = (call: string): boolean => /\bicon:\s*"arrow-right"/.test(call) && /\bbusyOnClick:\s*false\b/.test(call);

  const screenScripts = () => [path.join(DASHBOARD, "js", "screens", "kit.js"),
    ...filesUnder(path.join(DASHBOARD, "js", "screens", "tabs"), [".js"])];

  it("Cancel, Dismiss, Back, Skip and Keep buttons are secondary (grey), never blue or a link", () => {
    const bad: string[] = [];
    for (const file of screenScripts()) {
      for (const b of kitButtons(code(file))) {
        if (b.key && DECLINE_KEY.test(b.key) && b.kind && b.kind !== "secondary") {
          bad.push(`${rel(file)}: ${b.key} is kind ${b.kind}`);
        }
      }
    }
    // The standalone page's ui.button(label, onClick, kind): a decline label needs "secondary" as the kind.
    for (const file of [path.join(DASHBOARD, "js", "pages.js"), path.join(DASHBOARD, "js", "app.js")]) {
      const text = code(file);
      for (const m of text.matchAll(/\bui\.button\(\s*t\("([^"]+)"/g)) {
        const call = balanced(text, text.indexOf("(", m.index!));
        if (DECLINE_KEY.test(m[1]) && !/,\s*"secondary"\s*\)$/.test(call)) {
          bad.push(`${rel(file)}: ${m[1]} is not secondary`);
        }
      }
    }
    assert.deepEqual(bad, []);
  });

  it("the decline matcher sees a bad kind and passes a good one", () => {
    const find = (src: string) => kitButtons(src).filter((b) => b.key && DECLINE_KEY.test(b.key) && b.kind && b.kind !== "secondary");
    assert.equal(find('kit.button({ label: t("x.cancel"), kind: "link" })').length, 1);
    assert.equal(find('kit.button({ label: t("x.dismiss"), kind: "primary" })').length, 1);
    assert.equal(find('kit.button({ label: t("x.cancel"), kind: "secondary" })').length, 0);
    assert.equal(find('kit.button({ label: t("x.cancel") })').length, 0);
  });

  it("a link-kind button is an inline show/hide or more/fewer toggle or a navigation link, not a standalone choice", () => {
    const bad: string[] = [];
    for (const file of screenScripts()) {
      for (const b of kitButtons(code(file))) {
        // W10 added navigation links (arrow-right, nothing runs); any other link must still be a toggle by its key.
        if (b.kind === "link" && !(b.key && LINK_KEY.test(b.key)) && !isNavLink(b.call)) {
          bad.push(`${rel(file)}: ${b.key || "(computed label)"} is a link but not an inline toggle or navigation link`);
        }
      }
    }
    assert.deepEqual(bad, []);
  });

  // A button that runs an op in a row used to be named kind "link" through a constant (engines.js ROW_ACTION), which the
  // literal-kind check above cannot see. A constant that holds "link" and is then used as a kind is the same workaround.
  const aliasedLinkKinds = (text: string): string[] => {
    const names = [...text.matchAll(/\b(?:const|let|var)\s+(\w+)\s*=\s*"link"\s*;/g)].map((m) => m[1]);
    return names.filter((n) => new RegExp(`\\bkind:\\s*${n}\\b`).test(text));
  };

  it("no screen smuggles the link kind through a constant; a row button that runs an op is kind text-action", () => {
    const bad: string[] = [];
    for (const file of screenScripts()) {
      for (const n of aliasedLinkKinds(code(file))) {
        bad.push(`${rel(file)}: ${n} holds "link" and is used as a button kind; use kind: "text-action" for an op or a literal link for navigation`);
      }
    }
    assert.deepEqual(bad, []);
    // The matcher sees the workaround, and passes a plain literal.
    assert.deepEqual(aliasedLinkKinds('const ROW_ACTION = "link";\nkit.button({ kind: ROW_ACTION, onClick: run })'), ["ROW_ACTION"]);
    assert.deepEqual(aliasedLinkKinds('kit.button({ label: x, kind: "text-action", onClick: run })'), []);
  });

  it("a text-action button is a real action: it never carries the navigation arrow and keeps its busy state", () => {
    const bad: string[] = [];
    for (const file of screenScripts()) {
      for (const b of kitButtons(code(file))) {
        if (b.kind === "text-action" && (/\bicon:\s*"arrow-right"/.test(b.call) || /\bbusyOnClick:\s*false\b/.test(b.call))) {
          bad.push(`${rel(file)}: a text-action that navigates (arrow or no busy state) must be a link`);
        }
      }
    }
    assert.deepEqual(bad, []);
    // Row actions in the engines tab use the kind, so the guard sees them (two call sites).
    const engines = code(path.join(DASHBOARD, "js", "screens", "tabs", "engines.js"));
    assert.equal(kitButtons(engines).filter((b) => b.kind === "text-action").length, 2);
  });

  it("the navigation-link matcher needs both marks: the arrow icon and no busy state", () => {
    // Keeps the exemption narrow: a link that starts work (busy) or lacks the arrow is not passed as navigation.
    assert.equal(isNavLink('kit.button({ label: x, kind: "link", icon: "arrow-right", busyOnClick: false, onClick: go })'), true);
    assert.equal(isNavLink('kit.button({ label: x, kind: "link", icon: "arrow-right", onClick: go })'), false);
    assert.equal(isNavLink('kit.button({ label: x, kind: "link", busyOnClick: false, onClick: go })'), false);
  });

  it("at most one blue primary button in one button row (card)", () => {
    const bad: string[] = [];
    const primaries = (call: string) => (call.match(/kind:\s*"primary"|\bkit\.primary\(|,\s*"primary"\s*\)/g) || []).length;
    for (const file of [...screenScripts(), path.join(DASHBOARD, "js", "pages.js")]) {
      const text = code(file);
      // A button row is the el("div", { class: "kit-actions" | "actions" }, [...]) call that holds the buttons.
      for (const m of text.matchAll(/el\(\s*"div"\s*,\s*\{\s*class:\s*"(?:kit-actions|actions)"/g)) {
        const call = balanced(text, text.lastIndexOf("(", m.index! + 4));
        if (primaries(call) > 1) {
          bad.push(`${rel(file)}: a button row has ${primaries(call)} primary buttons`);
        }
      }
    }
    assert.deepEqual(bad, []);
  });

  it("every <button>, role=button, input button and toolkit button in a screen or page uses a shared base class", () => {
    const files = [
      ...filesUnder(path.join(DASHBOARD, "js"), [".js"]),
      ...filesUnder(DASHBOARD, [".html"]),
      ...filesUnder(path.join(EXTENSION, "src"), [".ts"])
    ];
    assert.ok(files.length > 0, "sources found");
    const bad = files.flatMap((file) => buttonMarkupProblems(rel(file), file.endsWith(".html") ? markup(file) : code(file)));
    assert.deepEqual(bad, []);
  });
});

// ---- status: one marker per fact (style guide 5.4) ----------------------------------

describe("status: one marker per fact (style guide 5.4)", () => {
  const rules = () => filesUnder(path.join(DASHBOARD, "css"), [".css"]).flatMap((file) => cssRulesOf(markup(file)));

  it("a status badge is a plain icon and word: no pill edge", () => {
    const base = rules().filter((r) => r.selectors.includes(".kit-status"));
    assert.ok(base.length > 0, ".kit-status rule found");
    // A border or a pill radius on the badge drew a second container inside a card that has its own edge.
    assert.ok(!base.some((r) => /(?:^|;)\s*border(?:-radius)?\s*:\s*(?!0\b|none\b)/.test(r.body)), "no badge border");
  });

  it("no name or title takes the status color (the icon and the card edge say the level)", () => {
    const colored = rules().filter((r) => r.selectors.some((x) => /(?:headline|group|fold)-title\b/.test(x))
      && /(?:^|;)\s*color\s*:\s*var\(--(?:state|status)-/.test(r.body));
    assert.deepEqual(colored.map((r) => r.selectors.join(", ")), []);
  });

  it("the tab badge is VS Code's plain count: frame.js gives it no status frame or icon", () => {
    const frame = code(path.join(DASHBOARD, "js", "screens", "frame.js"));
    const body = functionBody(frame, "setCount");
    assert.ok(body, "setCount found");
    assert.ok(!/statusFrame\([^,]+,\s*state\)/.test(body), "no status frame by level");
    assert.ok(!/kit\.icon\(/.test(body), "no status icon");
  });

  // Owner: "heavy left color bars". A status is one colored icon; nothing draws a colored edge for it.
  it("no status draws an edge: no rule gives a framed or level-* element a border", () => {
    const edged = rules().filter((r) => r.selectors.some((x) => /\.(?:kit-framed|level-[\w-]+)\b/.test(x))
      && /(?:^|;)\s*border(?:-left|-right|-top|-bottom)?(?:-color|-width)?\s*:/.test(r.body));
    assert.deepEqual(edged.map((r) => r.selectors.join(", ")), []);
  });

  // The level's own word is the tooltip and the screen reader's, not text beside the icon (Problems panel look).
  it("the default level word is read out but not drawn; a status's own word stays", () => {
    const word = rules().find((r) => r.selectors.includes(".kit-status:not(.is-custom) .kit-status-word"));
    assert.ok(word, "the hidden-word rule exists");
    assert.match(word!.body, /clip-path:\s*inset\(50%\)/);
    assert.doesNotMatch(word!.body, /display:\s*none|visibility:\s*hidden/);
  });
});

// ---- native look: flat sections, one scale, quiet rows (style guide 5.2, 5.3) ----------

describe("native look (style guide 5.2, 5.3)", () => {
  const rules = () => filesUnder(path.join(DASHBOARD, "css"), [".css"]).flatMap((file) => cssRulesOf(markup(file)));
  const screenSheets = () => [path.join(DASHBOARD, "css", "screens.css"), path.join(DASHBOARD, "css", "pluralPreview.css"),
    ...filesUnder(path.join(DASHBOARD, "css", "tabs"), [".css"])];

  // Owner: "boxed cards inside cards". A card is a flat section: no edge and no fill of its own.
  it("a card is flat: .kit-card has no edge and no fill", () => {
    const card = rules().filter((r) => r.selectors.includes(".kit-card"));
    assert.ok(card.length > 0, ".kit-card rule found");
    for (const r of card) {
      assert.doesNotMatch(r.body, /(?:^|;)\s*border\s*:\s*(?!0\b|none\b)/, "no card edge");
      const fill = fillOf(r.body);
      assert.ok(!fill || fill === "transparent", `card fill ${fill}`);
    }
  });

  // Owner: "many bordered buttons of equal weight", then "adjacent link text is hard to read". A row's non-primary,
  // non-link button is a quiet button: no fill at rest, the foreground color (never the link color), toolbar hover.
  it("a button inside a list row is a quiet button: no fill, the foreground color, toolbar hover", () => {
    // The rule's selector is ":is(.kit-row, ...) .btn:not(.btn-primary):not(.btn-link)"; the reader splits it at
    // commas, so the parts are joined again before matching. The hover rule shares the prefix and ends in ":hover:enabled".
    const joined = (r: CssRule): string => r.selectors.join(", ");
    const row = rules().find((r) => /\.kit-row\b[^{]*\.btn:not\(\.btn-primary\):not\(\.btn-link\)$/.test(joined(r)));
    assert.ok(row, "the row action rule exists");
    assert.equal(fillOf(row!.body), "transparent");
    assert.match(row!.body, /(?:^|;)\s*color\s*:\s*var\(--screen-fg\)/);
    assert.doesNotMatch(row!.body, /--screen-link/, "a quiet button is not link colored");
    assert.match(row!.body, /border-color\s*:\s*transparent/);
    const hover = rules().find((r) => /\.kit-row\b[^{]*:hover:enabled$/.test(joined(r)));
    assert.ok(hover, "the row hover rule exists");
    assert.match(fillOf(hover!.body) ?? "", /^var\(--toolbar-hover-bg\)/);
  });

  // Owner: "huge red headlines", "mixed control heights". One type scale, read from tokens.css.
  it("screen sheets size text only from the type scale tokens", () => {
    const bad: string[] = [];
    for (const file of screenSheets()) {
      for (const m of markup(file).matchAll(/font-size\s*:\s*([^;}]+)/g)) {
        const value = m[1].trim();
        if (!/^(?:var\(--text-(?:label|small|body|title)\)|inherit)$/.test(value)) {
          bad.push(`${rel(file)}: ${value}`);
        }
      }
    }
    // screens.css keeps literal sizes only where VS Code fixes them: 11 px panel tabs and badges, the 16 px
    // codicon glyph, and the 8 px code inside a fallback flag.
    assert.deepEqual(bad.filter((b) => !/screens\.css: (?:11|16|8)px$/.test(b)), []);
  });

  it("the scale is defined once, in tokens.css", () => {
    const tokens = fs.readFileSync(path.join(DASHBOARD, "css", "tokens.css"), "utf8");
    for (const name of ["--text-label", "--text-small", "--text-body", "--text-title", "--space-1", "--space-5",
      "--control-height", "--row-height"]) {
      assert.match(tokens, new RegExp(`${name}:\\s*[^;]+;`), name);
    }
  });

  // One height for every text box and drop-down (26 px), as VS Code's Settings editor draws them.
  it("text boxes and drop-downs share one shared rule at the control height", () => {
    const shared = rules().find((r) => r.selectors.includes("select") && r.selectors.some((x) => x.startsWith("input:is(")));
    assert.ok(shared, "the shared control rule exists");
    assert.match(shared!.body, /min-height\s*:\s*var\(--control-height\)/);
  });
  it("the kit's approval line never draws Disallow Changes", () => {
    const kit = code(path.join(DASHBOARD, "js", "screens", "kit.js"));
    assert.ok(!/"kit\.approval\.disallow"/.test(kit));
  });
});

// ---- nothing moves by itself (style guide 7.16) ----------------------------------------------------

/**
 * The body of the function or method that starts at `from` (the index of its name), found by counting braces from
 * the first "{" after it. Comments and strings are not stripped: the guards below only look for call names, which no
 * comment in these files spells with a dot and parentheses.
 */
function bodyAt(text: string, from: number): string {
  const open = text.indexOf("{", from);
  let depth = 0;
  for (let i = open; i < text.length; i += 1) {
    if (text[i] === "{") { depth += 1; }
    if (text[i] === "}") {
      depth -= 1;
      if (depth === 0) { return text.slice(open, i + 1); }
    }
  }
  return text.slice(open);
}

/** The body of a named method or function in a source file (`name(` at the start of a line, after modifiers). */
function namedBody(text: string, name: string): string | null {
  const match = new RegExp(`^\\s*(?:(?:private|public|async|static)\\s+)*(?:function\\s+)?${name}\\s*\\(`, "m").exec(text);
  return match ? bodyAt(text, match.index + match[0].length - 1) : null;
}

describe("nothing moves by itself (style guide 7.16)", () => {
  // The calls that switch a tab, open or reveal a panel or take focus.
  const MOVES = /\.(?:open|reveal|switchTo|focus|show)\(|executeCommand\(/;

  it("the body reader finds a method and stops at its closing brace", () => {
    const text = "class A {\n  private one(a: number): void {\n    if (a) { b(); }\n  }\n  two() { c(); }\n}";
    assert.equal(namedBody(text, "one"), "{\n    if (a) { b(); }\n  }");
    assert.equal(namedBody(text, "three"), null);
  });

  it("a check result, a check's progress, a run change or a helper poll never opens, switches or focuses a screen", () => {
    const panel = fs.readFileSync(path.join(EXTENSION, "src", "screens", "screenPanel.ts"), "utf8");
    // Every handler the scheduler, the run service and the helper poll call on the screens.
    for (const handler of ["checkChanged", "progressChanged", "runChanged", "liveRunsChanged", "helperChanged"]) {
      const body = namedBody(panel, handler);
      assert.ok(body, `screenPanel.ts still has ${handler}`);
      assert.ok(!MOVES.test(body!), `${handler} must not open, reveal, switch or focus (style guide 7.16)`);
    }
  });

  it("a screen shown without a person's click keeps the focus where it was", () => {
    const ext = fs.readFileSync(path.join(EXTENSION, "src", "extension.ts"), "utf8");
    // The panel is made and revealed with the caller's preserveFocus, never with focus forced.
    assert.match(ext, /preserveFocus: preserveFocus === true/);
    assert.match(ext, /panel\.reveal\(undefined, preserveFocus === true\)/);
    // Deep links from the sibling extensions open without taking focus.
    assert.match(ext, /openScreen: \(tab, focus\) => this\.openScreen\(tab, focus, undefined, false\)/);
  });

  it("a progress frame never rebuilds a list: no replaceChildren in a tab's frame handler or what it calls", () => {
    const tabs = path.join(DASHBOARD, "js", "screens", "tabs");
    const offenders: string[] = [];
    for (const file of filesUnder(tabs, [".js"])) {
      const text = fs.readFileSync(file, "utf8");
      const at = text.search(/\bframe: function\s*\(/);
      if (at < 0) { continue; }
      const frame = bodyAt(text, at);
      // The frame handler itself and every function of the same file it calls by name, one level down.
      const called = [...frame.matchAll(/\b([a-zA-Z_]\w*)\(/g)].map((m) => m[1]);
      const bodies: [string, string][] = [["frame", frame]];
      for (const name of new Set(called)) {
        const body = new RegExp(`function\\s+${name}\\s*\\(`).test(text) ? namedBody(text, name) : null;
        if (body) { bodies.push([name, body]); }
      }
      for (const [name, body] of bodies) {
        if (/replaceChildren|insertBefore|scrollIntoView|scrollTo\(/.test(body) && !FRAME_REDRAW_LEFT.has(`${path.basename(file)}:${name}`)) {
          offenders.push(`${path.basename(file)}:${name}`);
        }
      }
    }
    assert.deepEqual(offenders, []);
  });
});

/**
 * Frame paths that still rebuild part of a tab, each with the step that removes it (plans/history/2026.12/2026.12.13/activity_page_and_queue.md).
 * This list only shrinks.
 */
const FRAME_REDRAW_LEFT = new Set([
  // Translate's Open Engine fix beside the button is made or removed only when its need flips, never per tick.
  "translate.js:drawActions",
  // Compare Models redraws a part only when its data changed (redraw() compares a signature), never per tick.
  "benchmark.js:update",
]);

// Activity plan section 7, Step 4: no job progress bar, pace, elapsed count or job control is drawn outside the
// Activity view. The screens keep one "Show in Activity" line; the status bar and sidebar are plain links.
describe("one place for a run's progress (Activity plan, style guide 2.6)", () => {
  const screens = path.join(DASHBOARD, "js", "screens");
  const files = [...fs.readdirSync(screens).filter((f) => f.endsWith(".js") && f !== "kit.js").map((f) => path.join(screens, f)),
    ...fs.readdirSync(path.join(screens, "tabs")).filter((f) => f.endsWith(".js") && f !== "activity.js").map((f) => path.join(screens, "tabs", f))];

  it("no screen but Activity draws a progress bar, pace, working time or a job control", () => {
    const offenders: string[] = [];
    for (const file of files) {
      const src = fs.readFileSync(file, "utf8");
      // kit.bar() is the job progress bar; runPace and runWorkMs are a run's pace and working time; the jobs.* controls
      // and the "job" op are a helper job's buttons; kit.run.pause / kit.run.resume were the run bar's controls.
      for (const pattern of [/kit\.bar\(\)/, /kit\.runPace\(/, /kit\.runWorkMs\(/, /"jobs\.(pause|resume|cancel|run_now|reorder)"/,
        /op\("job"/, /"kit\.run\.(pause|resume|keep_going|measuring|elapsed)"/]) {
        if (pattern.test(src)) {
          offenders.push(`${path.basename(file)}: ${pattern}`);
        }
      }
    }
    assert.deepEqual(offenders, []);
  });

  it("the status bar and the sidebar draw no run counts, pace or percent badge", () => {
    const bar = fs.readFileSync(path.join(EXTENSION, "src", "statusBar.ts"), "utf8");
    assert.doesNotMatch(bar, /ends about|\{done\} of \{total\}", \{ label/);
    const sidebar = fs.readFileSync(path.join(EXTENSION, "src", "sidebar.ts"), "utf8");
    assert.doesNotMatch(sidebar, /runView\.badge|runItem|detailItem/);
  });
});

describe("Copy Path pair layout", () => {
  it(".kit-copy-pair is a joined inline-flex pair, never display: contents", () => {
    // display: contents removed the pair's box, so its two buttons took the parent's gap and wrapped apart.
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "screens.css"), "utf8");
    const rule = /(^|\n)\.kit-copy-pair\s*\{([^}]*)\}/.exec(css);
    assert.ok(rule, ".kit-copy-pair has no rule in screens.css");
    assert.doesNotMatch(rule[2], /display:\s*contents/);
    assert.match(rule[2], /display:\s*inline-flex/);
    assert.match(rule[2], /gap:\s*0/);
  });

  it("Copy Path is icon-only: its label is visually hidden in css and no screen file labels a button with it", () => {
    // Owner rule: Copy Path never shows visible text. The label moves into title/aria-label; a text label comes back
    // only by a new button built with the string, so the string may be used in kit.js (iconOnlyCopy) and nowhere else.
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "screens.css"), "utf8");
    const hidden = /(^|\n)\.kit-copy-label,[^{]*\{([^}]*)\}/.exec(css);
    assert.ok(hidden, ".kit-copy-label has no hiding rule in screens.css");
    assert.match(hidden[2], /position:\s*absolute/);
    assert.match(hidden[2], /clip-path:\s*inset\(50%\)/);
    const offenders: string[] = [];
    const walk = (dir: string): void => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) { walk(full); continue; }
        if (!entry.name.endsWith(".js") || entry.name === "kit.js") { continue; }
        if (/copy_path|"Copy Path"/.test(fs.readFileSync(full, "utf8"))) { offenders.push(path.relative(DASHBOARD, full)); }
      }
    };
    walk(path.join(DASHBOARD, "js"));
    assert.deepEqual(offenders, [], "a screen file builds its own Copy Path label: use copyPath: true or fixButton({ isPath: true })");
    // And no catalog carries a second Copy Path string beside kit.copy_path (single source).
    const dupes: string[] = [];
    for (const name of fs.readdirSync(path.join(DASHBOARD, "strings")).filter((n) => n.endsWith(".en.json"))) {
      const catalog = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", name), "utf8")) as Record<string, string>;
      for (const [key, value] of Object.entries(catalog)) {
        if (value === "Copy Path" && key !== "kit.copy_path") { dupes.push(name + ":" + key); }
      }
    }
    assert.deepEqual(dupes, []);
  });

  it("no screen file builds its own Copy Path control: only kit.js draws the twin (withCopyPath, copyPathButton, iconOnlyCopy)", () => {
    // Closing fix 6: the label guard above catches a hand-typed "Copy Path" string, but a screen could still hand-build the
    // twin (its classes or icon-only helper) or a copy button of its own, and drift from the one look and the check/cross
    // feedback. Comments are stripped first, because screen files explain the twin in prose. kit.js is the allow-list.
    const code = (text: string): string => text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/.*$/gm, "$1");
    // A screen may READ the pair's class (benchmark.js finds the opener inside the wrapper kit.button returned), so only
    // building one (class: "kit-copy-pair") counts, while the twin's own parts are never touched by a screen.
    const own = /class:\s*["'][^"']*kit-copy-pair|kit-copy-(twin|label|status)|iconOnlyCopy|withCopyPath|copyPathButton\(|["'`]Copy Path|kit\.copy_path|kit\.copy\.(done|not_done)|\bcopyRun\b/;
    const offenders: string[] = [];
    const walk = (dir: string): void => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) { walk(full); continue; }
        if (!entry.name.endsWith(".js") || entry.name === "kit.js") { continue; }
        if (own.test(code(fs.readFileSync(full, "utf8")))) { offenders.push(path.relative(DASHBOARD, full)); }
      }
    };
    walk(path.join(DASHBOARD, "js"));
    assert.deepEqual(offenders, [], "a screen file builds its own Copy Path control: use kit.button({ copyPath: true }) or kit.fixButton({ isPath: true })");
  });
});

// The recorded approval says nothing about read-only or a click just made, so only approval.ts reads it.
describe("style guard: one place reads the recorded approval", () => {
  it("no screen reads approval.approved outside approval.ts", () => {
    const files = [...filesUnder(path.join(EXTENSION, "src", "screens"), [".ts"]), ...filesUnder(path.join(DASHBOARD, "js", "screens"), [".js"])];
    assert.ok(files.length > 20, "the folders were found");
    const offenders = files.filter((f) => path.basename(f) !== "approval.ts" && /approval\??\.approved\b/.test(code(f))).map(rel);
    assert.deepEqual(offenders, [], "use approvalState or approvedShown from screens/approval.ts");
  });
});
