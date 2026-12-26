/*
 * Unit tests for the address parser behind the extension's UriHandler (src/uriHandler.ts). Pure: no vscode runtime.
 * The addresses are the ones scripts/.shared/hub/linkmark.py writes (target_uri).
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";
import * as fs from "node:fs";
import * as path from "node:path";

import { SECTION_IDS, TAB_IDS } from "../../src/screens/protocol";
import { parseUriTarget } from "../../src/uriHandler";
import { EXTENSION, REPO } from "./helpers";

describe("parseUriTarget", () => {
  it("opens every known tab and screen id from /openScreen/<id>", () => {
    // Walks the real lists, so a new tab is covered without editing this test.
    for (const id of [...TAB_IDS, ...SECTION_IDS]) {
      assert.deepEqual(parseUriTarget(`/openScreen/${id}`), { kind: "screen", id });
    }
  });

  it("maps a retired tab id to the tab that took over", () => {
    // Old links naming "overview" still open the Translate home (protocol.RETIRED_TABS).
    assert.deepEqual(parseUriTarget("/openScreen/overview"), { kind: "screen", id: "translate" });
  });

  it("carries a named section, and ignores a query that is not one word", () => {
    assert.deepEqual(parseUriTarget("/openScreen/languages", "section=files"), { kind: "screen", id: "languages", section: "files" });
    assert.deepEqual(parseUriTarget("/openScreen/languages", "section=a/b"), { kind: "screen", id: "languages" });
  });

  it("opens the last log from /openLastLog", () => {
    assert.deepEqual(parseUriTarget("/openLastLog"), { kind: "log" });
  });

  it("still serves the older /open?tab= form", () => {
    assert.deepEqual(parseUriTarget("/open", "tab=problems"), { kind: "screen", id: "problems" });
    assert.deepEqual(parseUriTarget("/open", "tab=nope"), { kind: "unknown" });
  });

  it("refuses unknown ids, extra segments, prototype names and other paths", () => {
    for (const path of ["/openScreen/nope", "/openScreen/", "/openScreen", "/openScreen/problems/x", "/openScreen/constructor",
      "/openScreen/__proto__", "/openLastLog/x", "/", "", "/runTranslate"]) {
      assert.deepEqual(parseUriTarget(path), { kind: "unknown" }, path);
    }
  });
});

describe("linkmark.py and package.json agree on the address", () => {
  // Reads the Python helper's source and the manifest, so a rename of either side fails here instead of silently
  // producing links VS Code routes to no extension.
  const pyFile = path.join(REPO, "scripts", ".shared", "hub", "linkmark.py");
  const manifestFile = path.join(EXTENSION, "package.json");
  const py = fs.readFileSync(pyFile, "utf8");
  const manifest = JSON.parse(fs.readFileSync(manifestFile, "utf8")) as { publisher: string; name: string };

  it("EXTENSION_ID equals publisher.name", () => {
    const id = /^EXTENSION_ID\s*=\s*"([^"]+)"/m.exec(py)?.[1];
    assert.equal(id, `${manifest.publisher}.${manifest.name}`);
  });

  it("the Python paths are the two this handler serves", () => {
    assert.match(py, /\{URI_BASE\}\/openLastLog/);
    assert.match(py, /\{URI_BASE\}\/openScreen\//);
    assert.deepEqual(parseUriTarget("/openLastLog"), { kind: "log" });
    assert.equal(parseUriTarget("/openScreen/problems").kind, "screen");
  });
});
