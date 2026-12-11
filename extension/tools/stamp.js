/*
 * Writes out/src/buildStamp.json, the hash of the sources this package is built from, so an installed copy can
 * tell that the source has changed since (src/selfUpdate.ts).
 *
 * Who runs it: npm's "vscode:prepublish" script, which vsce runs before every package and publish, after the
 * sources were compiled (the compiled selfUpdate.js is what makes the stamp, the same code that later compares it).
 */
"use strict";

const path = require("path");

/** tools/ -> extension/ */
const EXTENSION = path.resolve(__dirname, "..");

require("../out/src/selfUpdate.js").writeStamp(EXTENSION).catch((err) => {
  // A package without a stamp would read as out of date forever, so vsce must stop here.
  console.error(`stamp: ${(err && err.message) || err}`);
  process.exitCode = 1;
});
