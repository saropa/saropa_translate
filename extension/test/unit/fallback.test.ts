/*
 * The shared pieces of fallback.ts: the Python command, the child environment, the screen strings.
 * Isolation (repo rule 2): file reads are fakes.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { childEnv, pageStrings, pythonCommand } from "../../src/fallback";
import { DASHBOARD } from "./helpers";

describe("child processes", () => {
  it("never passes the owner go-ahead on", () => {
    assert.deepEqual(childEnv({ PATH: "p", SAROPA_TRANSLATE_OWNER_GO: "run-it", EMPTY: undefined }), { PATH: "p" });
  });

  it("python: the setting, else py -3 on Windows, else python3", () => {
    assert.deepEqual(pythonCommand(" C:\\Py\\python.exe ", "win32"), ["C:\\Py\\python.exe"]);
    assert.deepEqual(pythonCommand("py -3", "linux"), ["py", "-3"]);
    assert.deepEqual(pythonCommand("", "win32"), ["py", "-3"]);
    assert.deepEqual(pythonCommand("", "linux"), ["python3"]);
  });
});

describe("screen strings", () => {
  it("page strings fall back to English key by key, and a locale is never a path", () => {
    const files: Record<string, string> = { [path.join(DASHBOARD, "strings.en.json")]: '{"a": "A", "b": "B"}',
      [path.join(DASHBOARD, "strings.fr.json")]: '{"a": "Á"}' };
    const read = (f: string) => { if (f in files) { return files[f]; } throw new Error("ENOENT"); };
    assert.deepEqual(pageStrings(DASHBOARD, "fr", read), { a: "Á", b: "B" });
    assert.deepEqual(pageStrings(DASHBOARD, "../../x", read), { a: "A", b: "B" });
    assert.deepEqual(pageStrings(DASHBOARD, "ja", read), { a: "A", b: "B" });
  });

  it("page strings merge the per-area fragments, English under the locale's (contract C-E)", () => {
    const folder = path.join(DASHBOARD, "strings");
    const files: Record<string, string> = {
      [path.join(DASHBOARD, "strings.en.json")]: '{"a": "A"}',
      [path.join(folder, "kit.en.json")]: '{"kit.stop": "Stop", "kit.log": "Open Log"}',
      [path.join(folder, "kit.fr.json")]: '{"kit.stop": "Arreter"}',
      // Not <area>.<tag>.json: must not be merged.
      [path.join(folder, "kit.old.en.json")]: '{"kit.stale": "Old"}',
    };
    const read = (f: string) => { if (f in files) { return files[f]; } throw new Error("ENOENT"); };
    const list = () => ["kit.old.en.json", "kit.fr.json", "kit.en.json"];
    assert.deepEqual(pageStrings(DASHBOARD, "en", read, list), { a: "A", "kit.stop": "Stop", "kit.log": "Open Log" });
    assert.deepEqual(pageStrings(DASHBOARD, "fr", read, list), { a: "A", "kit.stop": "Arreter", "kit.log": "Open Log" });
    // No fragments folder: the main file alone, as before.
    assert.deepEqual(pageStrings(DASHBOARD, "fr", read, () => []), { a: "A" });
  });
});
