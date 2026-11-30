/*
 * Which folder the extension runs the Python tool from (W2-18): the copy inside the install
 * file first, then the checkout it runs from, then the saved setting.
 */
import assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import {
  buildCheckout, bundledTool, exportDataRoot, isRepo, REPO_MARKER, repoRoot, SETTINGS_ENV, writableRoot,
} from "../../src/paths";

/** A fake file check in which exactly the given folders are tool folders. */
function withTools(...folders: string[]): (file: string) => boolean {
  // isRepo asks for both of these files, so both are listed for every folder.
  const files = new Set(folders.flatMap((folder) => [
    path.join(folder, REPO_MARKER),
    path.join(folder, "dashboard", "index.html"),
  ]));
  return (file) => files.has(file);
}

describe("bundled tool", () => {
  const checkout = path.resolve("checkout");
  const saved = path.resolve("saved");
  const installed = path.resolve("extensions", "saropa.saropa-translate-0.1.0");
  const bundled = path.join(installed, "tool");

  it("is found in tool/ under the extension", () => {
    assert.equal(bundledTool(installed, withTools(bundled)), bundled);
    assert.equal(isRepo(bundled, withTools(bundled)), true);
  });

  it("is null without both marker files", () => {
    assert.equal(bundledTool(installed, withTools()), null);
    // The script alone is a half copy and must not be run.
    const scriptOnly = (file: string): boolean => file === path.join(bundled, REPO_MARKER);
    assert.equal(bundledTool(installed, scriptOnly), null);
  });

  it("wins over the saved setting", () => {
    assert.equal(repoRoot(saved, installed, withTools(bundled, saved)), bundled);
    assert.equal(repoRoot("", installed, withTools(bundled)), bundled);
  });

  it("wins over a surrounding checkout", () => {
    const source = path.join(checkout, "extension");
    const own = path.join(source, "tool");
    assert.equal(repoRoot("", source, withTools(checkout, own)), own);
  });

  it("leaves the earlier order in place when absent", () => {
    const source = path.join(checkout, "extension");
    // A run from source still uses its own checkout, not the setting.
    assert.equal(repoRoot(saved, source, withTools(checkout, saved)), checkout);
    // An installed copy without a bundle still reads the setting.
    assert.equal(repoRoot(saved, installed, withTools(saved)), saved);
    assert.equal(repoRoot("", installed, withTools(saved)), null);
  });

  it("is not taken from a relative extension path", () => {
    // A relative path would resolve against the folder VS Code was started in.
    assert.equal(bundledTool("ext", () => true), null);
  });
});

describe("writable data", () => {
  const checkout = path.resolve("checkout");
  const installed = path.resolve("extensions", "saropa.saropa-translate-0.1.0");
  const bundled = path.join(installed, "tool");
  const data = path.resolve("data");

  /** Tool folders, plus the two files only a developer checkout has. */
  function withCheckout(): (file: string) => boolean {
    const tools = withTools(checkout, bundled);
    const extra = new Set([path.join(checkout, "scripts", "build.py"), path.join(checkout, "extension", "package.json")]);
    return (file) => tools(file) || extra.has(file);
  }

  it("leaves the bundled tool for the data folder and keeps a checkout", () => {
    assert.equal(writableRoot(bundled, installed, data, withCheckout()), data);
    assert.equal(writableRoot(checkout, installed, data, withCheckout()), checkout);
  });

  it("hands the setting to children and restores the start value", () => {
    const env: Record<string, string | undefined> = {};
    exportDataRoot(data, env, undefined);
    assert.equal(env[SETTINGS_ENV], data);
    exportDataRoot("", env, undefined);
    assert.equal(SETTINGS_ENV in env, false);
    exportDataRoot("", env, "start");
    assert.equal(env[SETTINGS_ENV], "start");
  });

  it("runs build commands only in a checkout, never in the bundle", () => {
    assert.equal(buildCheckout("", installed, [checkout], withCheckout()), checkout);
    assert.equal(buildCheckout(checkout, installed, [], withCheckout()), checkout);
    assert.equal(buildCheckout(bundled, installed, [bundled], withCheckout()), null);
  });
});
