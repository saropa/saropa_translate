/*
 * Generates l10n/bundle.l10n.json from the t("English") calls in src/ (npm run l10n).
 *
 * Why a generator: many packages add strings in parallel, and a hand-edited bundle conflicts on
 * every merge. The output depends only on the sources (sorted keys), so after a conflict running it
 * again gives the one right file.
 *
 *   node tools/l10n.js           writes the bundle
 *   node tools/l10n.js --check   writes nothing; exit 1 when the file on disk is out of date
 *
 * The sources are read with the TypeScript parser, not a regular expression, so a call inside a
 * comment or a string is not counted and a message split with "+" is joined.
 */
"use strict";

const fs = require("fs");
const path = require("path");
// A devDependency of the extension; this script runs only on a development checkout.
const ts = require("typescript");

/** tools/ -> extension/ */
const EXTENSION = path.resolve(__dirname, "..");
const SOURCES = path.join(EXTENSION, "src");
const BUNDLE = path.join(EXTENSION, "l10n", "bundle.l10n.json");

/** Every .ts file under dir, subfolders included (the screens and checks live in subfolders). */
function sourceFiles(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...sourceFiles(full));
    } else if (entry.name.endsWith(".ts") && !entry.name.endsWith(".d.ts")) {
      out.push(full);
    }
  }
  // A fixed order, so error messages and duplicates are stable across machines.
  return out.sort();
}

/** True for t(...) and x.t(...), which covers vscode.l10n.t and the injected Translate function. */
function isTranslateCall(node) {
  const callee = node.expression;
  if (ts.isIdentifier(callee)) {
    return callee.text === "t";
  }
  return ts.isPropertyAccessExpression(callee) && callee.name.text === "t";
}

/** The fixed text of an expression, or null when it is only known at run time. */
function literalText(node) {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
    return node.text;
  }
  if (ts.isParenthesizedExpression(node)) {
    return literalText(node.expression);
  }
  // A long message written as "first part " + "second part".
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    const left = literalText(node.left);
    const right = literalText(node.right);
    return left === null || right === null ? null : left + right;
  }
  return null;
}

/** The English messages passed to t() in one source text, in the order they appear. */
function messagesIn(fileName, text) {
  const found = [];
  const source = ts.createSourceFile(fileName, text, ts.ScriptTarget.Latest, true);
  const visit = (node) => {
    if (ts.isCallExpression(node) && isTranslateCall(node) && node.arguments.length > 0) {
      const message = literalText(node.arguments[0]);
      // A variable argument is skipped: its texts are literals at another t() call.
      if (message !== null) {
        found.push(message);
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

/** Message -> the files (relative to src/, forward slashes) that use it. */
function collect(dir = SOURCES) {
  const uses = new Map();
  for (const file of sourceFiles(dir)) {
    const name = path.relative(dir, file).split(path.sep).join("/");
    for (const message of messagesIn(name, fs.readFileSync(file, "utf8"))) {
      if (!uses.has(message)) {
        uses.set(message, new Set());
      }
      uses.get(message).add(name);
    }
  }
  return uses;
}

/** The bundle file text for a set of messages: English maps to itself, keys sorted. */
function bundleText(messages) {
  const sorted = [...messages].sort();
  // Object.fromEntries keeps this order for text keys; none of the messages is a bare number.
  return JSON.stringify(Object.fromEntries(sorted.map((m) => [m, m])), null, 2) + "\n";
}

/** Write the bundle, or with --check only compare it. Returns the process exit code. */
function main(argv) {
  const check = argv.includes("--check");
  const text = bundleText(collect().keys());
  // Compared without carriage returns: git may check the file out with Windows line ends.
  const current = fs.existsSync(BUNDLE) ? fs.readFileSync(BUNDLE, "utf8").replace(/\r\n/g, "\n") : "";
  if (current === text) {
    console.log("bundle.l10n.json is up to date.");
    return 0;
  }
  if (check) {
    console.error("bundle.l10n.json is out of date: run npm run l10n");
    return 1;
  }
  fs.writeFileSync(BUNDLE, text, "utf8");
  console.log(`bundle.l10n.json written (${Object.keys(JSON.parse(text)).length} texts).`);
  return 0;
}

// The tests require() this file for collect(); only a direct run writes anything.
if (require.main === module) {
  process.exitCode = main(process.argv.slice(2));
}

module.exports = { SOURCES, BUNDLE, sourceFiles, messagesIn, collect, bundleText, main };
