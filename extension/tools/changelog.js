/*
 * Writes extension/CHANGELOG.md as a copy of the repo root CHANGELOG.md (npm run changelog).
 *
 * Why a copy: the root CHANGELOG.md is the only changelog written by hand. vsce ships the
 * CHANGELOG.md that sits next to package.json (the Marketplace "Changelog" tab), so the
 * extension folder needs one. A symlink is not used: Windows checkouts without symlink rights
 * get a plain text file instead, and vsce would package that one-line path. The copy is
 * git-ignored and made on demand.
 *
 * Who runs it: npm's "vscode:prepublish" script, which vsce runs before every package and
 * publish that builds the .vsix itself. build.py package (vsce package) and publish.py (which
 * uploads the file build.py package made) both go through it; build.py package also refuses a
 * .vsix without the changelog. This file is the one copy implementation.
 *
 *   node tools/changelog.js           writes extension/CHANGELOG.md
 *   node tools/changelog.js --check   writes nothing; exit 1 when the copy is missing or stale
 *
 * The bytes are copied unchanged, so the root file's absolute links work in both places.
 */
"use strict";

const fs = require("fs");
const path = require("path");

/** tools/ -> extension/ */
const EXTENSION = path.resolve(__dirname, "..");
/** The hand-written source: the repo root, one folder above extension/. */
const SOURCE = path.join(EXTENSION, "..", "CHANGELOG.md");
/** The generated copy vsce packages. */
const TARGET = path.join(EXTENSION, "CHANGELOG.md");

/**
 * Copy `source` to `target` byte for byte. Returns true when the target changed.
 * An unchanged target is not rewritten, so its timestamp does not move on every build.
 */
function copyChangelog(source = SOURCE, target = TARGET) {
  // A missing root changelog is a broken checkout: fail loudly instead of shipping no notes.
  if (!fs.existsSync(source)) {
    throw new Error(`root changelog not found: ${source}`);
  }
  const text = fs.readFileSync(source);
  // Skip the write when the copy is already current (the common case on repeated builds).
  if (fs.existsSync(target) && fs.readFileSync(target).equals(text)) {
    return false;
  }
  fs.writeFileSync(target, text);
  return true;
}

/** True when `target` exists and holds exactly the bytes of `source`. */
function isCurrent(source = SOURCE, target = TARGET) {
  // Either file missing means the copy cannot be current.
  if (!fs.existsSync(source) || !fs.existsSync(target)) {
    return false;
  }
  return fs.readFileSync(source).equals(fs.readFileSync(target));
}

module.exports = { copyChangelog, isCurrent, SOURCE, TARGET };

// Run as a script (npm run changelog / vscode:prepublish); a require() from a test does nothing.
if (require.main === module) {
  try {
    // --check is for scripts that only want to know; it never writes.
    if (process.argv.includes("--check")) {
      const current = isCurrent();
      console.log(current ? "changelog: extension/CHANGELOG.md is current"
        : "changelog: extension/CHANGELOG.md is missing or out of date; run npm run changelog");
      process.exitCode = current ? 0 : 1;
    } else {
      const changed = copyChangelog();
      console.log(changed ? "changelog: copied CHANGELOG.md into extension/"
        : "changelog: extension/CHANGELOG.md already current");
    }
  } catch (error) {
    // A failed copy must stop vsce: a .vsix without its changelog would ship.
    console.error(`changelog: ${error.message}`);
    process.exitCode = 1;
  }
}
