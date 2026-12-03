/*
 * Guards for the one-marker rule (kit.settleMarkers): the walker only quiets what it knows (kit-framed
 * boxes, kit-status badges, toned warning icons). Stacked warnings come back, with every behavior test
 * still green, when a screen draws a warning some other way. These guards read the sources and fail on:
 *   1. a screen CSS rule that paints with a warning or error color and is not listed below;
 *   2. a warning-toned icon the screen scripts draw that the walker does not count;
 *   3. a CSS rule that beats the quiet look (more specific, later at equal weight, or !important).
 * A new entry in a list is a decision: it says why that color is not a second marker of a status.
 *
 * Isolation (repo rule 2): only repository files are read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { DASHBOARD } from "./helpers";

// ---- allow-list: warning colors that are not a second marker --------------------

/** "sheet|selector" of every screen rule that may use a warning or error color, grouped by why. */
const KNOWN = new Set<string>([
  // The walker's own marks: it quiets these.
  "screens.css|.level-attention", "screens.css|.level-problem",
  "screens.css|.kit-status", "screens.css|.kit-status .codicon",
  "screens.css|.kit-framed.level-ok", "screens.css|.kit-framed.level-attention",
  "screens.css|.kit-framed.level-problem", "screens.css|.kit-framed.level-checking",
  // The neutral frame (old NLLB found, never run here) uses the quiet "checking" color: a plain fact, not a warning.
  "screens.css|.kit-framed.level-neutral",
  // The one-line result of Set Model Folder on the NLLB row: a text line colored by its outcome, not a marker box.
  "tabs/engines.css|.engines-engine-note",
  "screens.css|body.vscode-high-contrast .kit-framed.kit-framed",
  "screens.css|.codicon.tone-warn", "screens.css|.codicon.tone-bad",
  "screens.css|.kit-confirm",
  // Title text of a marking box; each has a quiet rule that returns it to the normal color.
  "screens.css|.kit-headline.tone-warn .kit-headline-title", "screens.css|.kit-headline.tone-bad .kit-headline-title",
  "screens.css|.kit-group.tone-warn .kit-group-title", "screens.css|.kit-group.tone-bad .kit-group-title",
  "screens.css|.kit-failure", "screens.css|.kit-failure .kit-headline-title",
  // A refused write: its own failure, kept on purpose inside any group.
  "screens.css|.kit-row.is-error", "screens.css|.kit-row-status",
  // The run bar and tab badge live outside the tab panels.
  "screens.css|.run-bar.phase-failed", "screens.css|.run-icon .codicon.tone-bad",
  // The paused run bar: like the run bar it lives outside the tab panels, and frame.js marks it with
  // kit.statusFrame(pausedBox, "attention") beside its fix (Resume). Fix: the pause feature added the rule
  // without listing it here, so this guard failed on main.
  "screens.css|.run-paused",
  // Data, not a status mark: ring arcs, meter parts, bar fills, changed-text underline.
  "screens.css|.kit-ring-arc.tone-warn", "screens.css|.kit-ring-arc.tone-bad",
  "progress.css|.progress-line", "progress.css|.progress-marker", "progress.css|.progress-hollow",
  "progress.css|.progress-swatch", "progress.css|.progress-arc",
  "tabs/overview.css|.ov-meter-part.tone-warn", "tabs/overview.css|.ov-meter-part.tone-bad",
  "tabs/benchmark.css|.bench-bar-fill.is-broken", "tabs/problems.css|.pr-mark",
  // Detail inside an editor or list: says which typed text or which date is wrong.
  "pluralPreview.css|.pp-status.tone-bad", "pluralPreview.css|.pp-form.is-problem .pp-word",
  "pluralPreview.css|.pp-form.is-problem .pp-label", "pluralPreview.css|.pp-mark.tone-bad",
  "pluralPreview.css|.pp-mark.tone-warn", "tabs/review.css|.review-edit-warn", "tabs/engines.css|.engines-stale",
]);

/** Toned icons that are data (a trend arrow, a passed check), never a warning mark. */
const DATA_ICONS = new Set(["arrow-up", "arrow-down", "pass"]);

// ---- a small CSS reader ---------------------------------------------------------

interface Rule { sheet: string; selector: string; body: [string, string][]; order: number; }

/** Split text at top-level separators (not inside parentheses or brackets). */
function splitTop(text: string, separators: RegExp): string[] {
  const out: string[] = [];
  let depth = 0;
  let part = "";
  for (const ch of text) {
    depth += ch === "(" || ch === "[" ? 1 : ch === ")" || ch === "]" ? -1 : 0;
    if (!depth && separators.test(ch)) {
      out.push(part);
      part = "";
    } else {
      part += ch;
    }
  }
  return out.concat(part).map((p) => p.trim()).filter(Boolean);
}

/** The rules of one sheet, one per selector of a list; @media is entered, @keyframes skipped. */
function parse(sheet: string, css: string, start: number): Rule[] {
  const rules: Rule[] = [];
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const read = (from: number, to: number) => {
    let at = from;
    while (at < to) {
      const open = text.indexOf("{", at);
      if (open < 0 || open >= to) {
        return;
      }
      let depth = 1;
      let end = open + 1;
      while (end < to && depth) {
        depth += text[end] === "{" ? 1 : text[end] === "}" ? -1 : 0;
        end += 1;
      }
      const head = text.slice(at, open).split(";").pop()!.trim();
      if (/^@(media|supports)/.test(head)) {
        read(open + 1, end - 1);
      } else if (!head.startsWith("@")) {
        const body = splitTop(text.slice(open + 1, end - 1), /;/).map((d): [string, string] => {
          const colon = d.indexOf(":");
          return [d.slice(0, colon).trim(), d.slice(colon + 1).trim()];
        });
        splitTop(head, /,/).forEach((selector) => rules.push({ sheet, selector, body, order: start + rules.length }));
      }
      at = end;
    }
  };
  read(0, text.length);
  return rules;
}

/** The screens' own sheets, in the order screens.html loads them. */
function screenSheets(): [string, string][] {
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  return Array.from(html.matchAll(/<link rel="stylesheet" href="css\/([^"]+)">/g))
    .map((m): [string, string] => [m[1], fs.readFileSync(path.join(DASHBOARD, "css", m[1]), "utf8")]);
}

function allRules(sheets: [string, string][]): Rule[] {
  let order = 0;
  return sheets.flatMap(([name, css]) => {
    const rules = parse(name, css, order);
    order += rules.length;
    return rules;
  });
}

// ---- guard 1: warning colors ----------------------------------------------------

/** A value that names a warning or error color of its own. */
const WARNING_SOURCE = /editorWarning|editorError|errorForeground|inputValidation-(warning|error)|--state-(warn|bad)|--color-(warn|bad)|\b(red|orange|yellow|Mark|ActiveText)\b/;

/** "sheet|selector" of every rule that paints with a warning color, through any chain of variables. */
function warningRules(sheets: [string, string][]): string[] {
  const rules = allRules(sheets);
  const tainted = new Set<string>();
  const warns = (value: string) => WARNING_SOURCE.test(value)
    || Array.from(value.matchAll(/var\(\s*(--[\w-]+)/g)).some((m) => tainted.has(m[1]));
  // Variables defined from a warning color are warning colors too (--status-color, --confirm-border).
  for (let size = -1; size !== tainted.size;) {
    size = tainted.size;
    rules.forEach((r) => r.body.forEach(([name, value]) => {
      if (name.startsWith("--") && warns(value)) {
        tainted.add(name);
      }
    }));
  }
  const found = rules.filter((r) => r.sheet !== "tokens.css" && r.body.some(([name, value]) => !name.startsWith("--") && warns(value))
    // The two level classes only set the variable; list them so a third such class is noticed.
    || r.sheet !== "tokens.css" && r.body.some(([name, value]) => name === "--status-color" && /attention|problem/.test(value)));
  return Array.from(new Set(found.map((r) => `${r.sheet}|${r.selector}`)));
}

// ---- guard 3: nothing beats the quiet look --------------------------------------

/** Specificity as one comparable number: ids, then classes and pseudo-classes, then types. */
function specificity(selector: string): number {
  let total = 0;
  // :is(), :not() and :has() weigh as their heaviest argument; :where() weighs nothing.
  const rest = selector.replace(/:(is|not|has|where)\(([^()]*(?:\([^()]*\))?[^()]*)\)/g, (_all, name, args) => {
    total += name === "where" ? 0 : Math.max(...splitTop(args, /,/).map(specificity));
    return "";
  });
  total += (rest.match(/#[\w-]+/g) || []).length * 10000;
  total += (rest.match(/\.[\w-]+|\[[^\]]*\]|(?<!:):(?!:)[\w-]+(\([^)]*\))?/g) || []).length * 100;
  total += (rest.match(/(^|[\s>+~])[a-z][\w-]*|::[\w-]+/g) || []).length;
  return total;
}

/** The properties the quiet look controls, by what a rival declaration would change. */
const GROUPS: [string, RegExp][] = [
  ["border", /^border(-left)?(-color|-width|-style)?$/], ["background", /^background(-color)?$/],
  ["display", /^display$/], ["color", /^color$/],
];
/** Classes of the elements the walker can quiet, or of the text inside them it recolors. */
const QUIETABLE = ["kit-framed", "level-attention", "level-problem", "kit-confirm", "kit-status", "codicon",
  "kit-headline-title", "kit-group-title"];

const classes = (compound: string) => (compound.match(/\.[\w-]+/g) || []).map((c) => c.slice(1));
const compounds = (selector: string) => splitTop(selector.replace(/\s*([>+~])\s*/g, " "), /\s/);

/** Rules that would win over a quiet rule on an element the walker quieted. */
function overrides(sheets: [string, string][]): string[] {
  const rules = allRules(sheets);
  const quiet = rules.filter((r) => r.selector.includes(".kit-quiet"));
  const found: string[] = [];
  rules.filter((r) => !r.selector.includes(".kit-quiet")).forEach((rival) => {
    const parts = compounds(rival.selector);
    const subject = classes(parts[parts.length - 1]);
    GROUPS.forEach(([group, property]) => {
      const declared = rival.body.filter(([name]) => property.test(name));
      if (!declared.length) {
        return;
      }
      // Quiet rules for the same thing: same subject class, and conditions the rival also satisfies.
      const applicable = quiet.filter((q) => {
        const qParts = compounds(q.selector);
        const qSubject = classes(qParts[qParts.length - 1]).filter((c) => QUIETABLE.includes(c));
        const outer = qParts.slice(0, -1).join(" ");
        const need = classes(outer).filter((c) => c !== "kit-quiet");
        return q.body.some(([name]) => property.test(name)) && qSubject.some((c) => subject.includes(c))
          && need.every((c) => classes(parts.slice(0, -1).join(" ")).includes(c));
      });
      if (!applicable.length) {
        return;
      }
      const weight = specificity(rival.selector);
      const beaten = applicable.some((q) => specificity(q.selector) > weight
        || specificity(q.selector) === weight && q.order > rival.order);
      const forced = declared.some(([, value]) => value.includes("!important"));
      if (!beaten || forced) {
        found.push(`${rival.sheet}|${rival.selector}|${group}`);
      }
    });
  });
  return found;
}

// ---- guard 2: warning icons -----------------------------------------------------

/** Every screen script, as text without comments. */
function screenScripts(): [string, string][] {
  const dir = path.join(DASHBOARD, "js", "screens");
  const files = [dir, path.join(dir, "tabs")].flatMap((d) => fs.readdirSync(d).filter((f) => f.endsWith(".js")).map((f) => path.join(d, f)));
  return files.map((f): [string, string] => [path.basename(f),
    fs.readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, "")]);
}

/** The icon names the walker counts, read from the kit itself. */
function walkerIcons(): string[] {
  const kit = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "kit.js"), "utf8");
  const list = /const MARK_ICONS = \[([^\]]*)\]/.exec(kit)![1];
  return Array.from(list.matchAll(/codicon-([\w-]+)/g)).map((m) => m[1]);
}

/**
 * Warning-toned icons the walker would not count. Literal names are read from each icon() call with a
 * tone; a name chosen at run time must be one of the listed places, whose tables are checked too.
 */
function unknownIcons(scripts: [string, string][]): string[] {
  const known = walkerIcons();
  const found: string[] = [];
  const dynamic: string[] = [];
  scripts.forEach(([file, code]) => {
    Array.from(code.matchAll(/\bicon\(((?:[^(){}]|\([^()]*\))*?),\s*\{\s*tone:\s*([^}]*)\}/g)).forEach(([, first, tone]) => {
      // Only a tone that can be a warning matters; "ok", "info" and "run" never mark one.
      if (/^\s*"(ok|info|run)"/.test(tone)) {
        return;
      }
      // The compared words of a ternary ('x === "warn"') are not icon names; drop them first.
      const names = Array.from(first.replace(/[!=]==?\s*"[\w-]+"/g, "").matchAll(/"([\w-]+)"/g)).map((m) => m[1]);
      if (!names.length) {
        dynamic.push(`${file}: ${first.trim()}`);
      }
      names.filter((n) => !known.includes(n) && !DATA_ICONS.has(n)).forEach((n) => found.push(`${file}: ${n}`));
    });
    // The kit's tone-to-icon table: every warning tone must map to a counted shape.
    const table = /function toneIcon\(tone\) \{\s*return \{([^}]*)\}/.exec(code);
    Array.from(table ? table[1].matchAll(/(warn|bad|missing): "([\w-]+)"/g) : [])
      .filter((m) => !known.includes(m[2])).forEach((m) => found.push(`${file}: toneIcon ${m[1]} ${m[2]}`));
  });
  const expected = ["kit.js: toneIcon(item.tone)", "kit.js: toneIcon(tone)", "pluralPreview.js: look[0]"];
  return found.concat(dynamic.filter((d) => !expected.includes(d)).map((d) => `run-time icon name, ${d}`));
}

// ---- the tests ------------------------------------------------------------------

describe("one marker per status: source guards", () => {
  it("every screen rule with a warning or error color is one the rule knows about", () => {
    const unknown = warningRules(screenSheets()).filter((key) => !KNOWN.has(key));
    assert.deepEqual(unknown, [], "mark it with kit.statusFrame, kit.status or a toned warning icon, or list why it is not a marker");
  });

  it("every warning-toned icon is one the walker counts", () => {
    assert.deepEqual(unknownIcons(screenScripts()), []);
  });

  it("no rule beats the quiet look", () => {
    assert.deepEqual(overrides(screenSheets()), []);
  });

  // The guards are only worth something while they still catch what they were written for.
  it("catches a new warning color, a new icon and a heavier rule", () => {
    const sheets = screenSheets();
    const bad: [string, string] = ["tabs/new.css", ":root { --mine: var(--status-problem); }\n"
      + ".new-card { border-color: var(--mine); }\n@media (max-width: 400px) { .new-note { color: orange; } }\n"
      + ".new-tab .kit-framed.level-attention.is-wide { border-left-width: 3px; }\n"
      + ".kit-confirm { background: Canvas !important; }\n"];
    const withBad = sheets.concat([bad]);
    assert.deepEqual(warningRules(withBad).filter((key) => !KNOWN.has(key)), ["tabs/new.css|.new-card", "tabs/new.css|.new-note"]);
    assert.deepEqual(overrides(withBad), ["tabs/new.css|.new-tab .kit-framed.level-attention.is-wide|border",
      "tabs/new.css|.kit-confirm|background"]);
    assert.deepEqual(unknownIcons([["new.js", "kit.icon(\"flame\", { tone: \"bad\" }); kit.icon(name, { tone: \"warn\" });"]]),
      ["new.js: flame", "run-time icon name, new.js: name"]);
  });
});
