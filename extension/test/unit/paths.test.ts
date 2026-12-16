/*
 * Which folder the extension runs the Python tool from (W2-18): the copy inside the install
 * file first, then the checkout it runs from, then the saved setting.
 */
import assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import {
  buildCheckout, bundledTool, dataRoot, defaultRoot, exportDataRoot, isRepo, REPO_MARKER, repoRoot, RootProbe, SETTINGS_ENV,
  tempFolder, writableRoot,
} from "../../src/paths";
import * as fs from "fs";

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

/** One row of the case table shared with hub/tests/test_data_root.py (the Python twin of defaultRoot). */
interface RootCase {
  name: string;
  env: Record<string, string>;
  saved?: string;
  checkout: string | null;
  mounted: string[];
  expect: string;
}

describe("default data root agrees with hub/settings/paths.py default_root", () => {
  // The same file the Python test reads: a row both sides get wrong fails both suites.
  const table = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "..", "test", "fixtures", "data_root_cases.json"), "utf8")) as
    { cases: RootCase[] };

  it("has the shared rows", () => {
    assert.ok(table.cases.length >= 10);
  });

  for (const row of table.cases) {
    it(row.name, () => {
      const probe: RootProbe = { windows: true, checkout: row.checkout, savedOllamaModels: () => row.saved ?? null,
        driveExists: (drive) => row.mounted.includes(drive) };
      // The case table spells Windows paths; compare with one separator so the host OS does not matter.
      assert.equal(defaultRoot(row.env, "H", probe).replace(/\//g, "\\"), row.expect);
    });
  }
});

describe("data root choice order", () => {
  const probe: RootProbe = { windows: true, checkout: "D:\\src\\tool", savedOllamaModels: () => null, driveExists: () => true };

  it("the user's folder and the override variable win over the derived default", () => {
    assert.equal(dataRoot("X:\\mine", { OLLAMA_MODELS: "F:\\Ollama" }, "H", probe), "X:\\mine");
    assert.equal(dataRoot("", { OLLAMA_MODELS: "F:\\Ollama", [SETTINGS_ENV]: "Y:\\env" }, "H", probe), "Y:\\env");
    assert.equal(dataRoot("", { OLLAMA_MODELS: "F:\\Ollama" }, "H", probe), "F:\\Ollama\\saropa-translate-data");
  });

  it("short-lived files go in the tmp folder of the root", () => {
    assert.equal(tempFolder("F:\\r"), path.join("F:\\r", "tmp"));
  });
});
