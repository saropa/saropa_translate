/*
 * Agent access in VS Code (WS25 task 5): the MCP server definition handed to VS Code, the two
 * editor tools' input handling, and the proposal review texts. Fakes only: no VS Code, no process.
 */
import assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import {
  MCP_PROVIDER_ID, OPEN_FINDING_TOOL, SHOW_PAGE_TOOL, decisionText, findingLine, openFindingTarget, proposalItem, serverSpec,
  showPageTarget,
} from "../../src/agents";
import { ProjectCheck } from "../../src/checks/types";
import { SETTINGS_ENV } from "../../src/paths";
import { TAB_IDS } from "../../src/screens/protocol";
import { EXTENSION, t } from "./helpers";

const manifest = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8"));
/** The pages the editor tool offers: the screen tabs. */
const PAGE_IDS: string[] = [...TAB_IDS];

describe("MCP server definition", () => {
  const repo = path.resolve("hub");

  it("is one stdio server running translate.py mcp with the configured Python", () => {
    const spec = serverSpec({ repo, python: ["py", "-3"], dataOverride: "" });
    assert.ok(spec);
    assert.equal(spec.command, "py");
    assert.deepEqual(spec.args, ["-3", path.join(repo, "scripts", "translate.py"), "mcp"]);
    assert.deepEqual(spec.env, {});
  });

  it("passes the data folder setting so the agent sees the same hub", () => {
    const spec = serverSpec({ repo, python: ["python3"], dataOverride: " D:/data " });
    assert.deepEqual(spec?.env, { [SETTINGS_ENV]: "D:/data" });
    assert.deepEqual(spec?.args.slice(-1), ["mcp"]);
  });

  it("changes version when a folder changes, so VS Code restarts the server", () => {
    const a = serverSpec({ repo, python: ["py", "-3"], dataOverride: "" });
    const b = serverSpec({ repo: path.resolve("other"), python: ["py", "-3"], dataOverride: "" });
    assert.notEqual(a?.version, b?.version);
  });

  it("is absent without a hub folder", () => {
    assert.equal(serverSpec({ repo: null, python: ["py", "-3"], dataOverride: "" }), null);
  });

  it("matches the manifest's provider and tools, and VS Code 1.101 or later", () => {
    const contributes = manifest.contributes;
    assert.deepEqual(contributes.mcpServerDefinitionProviders.map((p: { id: string }) => p.id), [MCP_PROVIDER_ID]);
    assert.deepEqual(contributes.languageModelTools.map((p: { name: string }) => p.name), [OPEN_FINDING_TOOL, SHOW_PAGE_TOOL]);
    assert.match(manifest.engines.vscode, /^\^1\.(1\d\d)\./);
    assert.ok(Number(manifest.engines.vscode.split(".")[1]) >= 101);
    // The page tool lists exactly the screen tabs.
    const pages = contributes.languageModelTools[1].inputSchema.properties.page.enum;
    assert.deepEqual(pages, [...PAGE_IDS]);
  });
});

describe("editor tools", () => {
  it("takes the key's line from the hub's check, not from the file's text", () => {
    const folder = path.resolve("proj");
    const de = path.join(folder, "lib", "l10n", "app_de.arb");
    const en = path.join(folder, "lib", "l10n", "app_en.arb");
    const doc = {
      project: { folder },
      problems: [{ key: "greeting", resource: "lib/l10n/app_de.arb", file: "lib/l10n/app_de.arb", line: 7 },
        { key: "gone", resource: "lib/l10n/app_de.arb", file: "lib/l10n/app_de.arb", line: null }],
      extra_keys: { count: 1, items: [{ key: "old", resource: "lib/l10n/app_de.arb", locale: "de", file: "lib/l10n/app_de.arb", line: 12 }] },
      unused: [{ key: "banner", resource: "lib/l10n/app_en.arb", dynamic: false, file: "lib/l10n/app_en.arb", line: 30 }],
    } as unknown as ProjectCheck;
    assert.equal(findingLine(doc, de, "greeting", false), 7);
    assert.equal(findingLine(doc, de, "old", false), 12);
    assert.equal(findingLine(doc, en, "banner", false), 30);
    // A missing text (null), an unknown key, another file and no check: no line, never a guess.
    assert.equal(findingLine(doc, de, "gone", false), undefined);
    assert.equal(findingLine(doc, de, "absent", false), undefined);
    assert.equal(findingLine(doc, en, "greeting", false), undefined);
    assert.equal(findingLine(null, de, "greeting", false), undefined);
    // Windows paths ignore case.
    assert.equal(findingLine(doc, de.toUpperCase(), "greeting", true), 7);
  });

  it("an older tool's check without file and line gives no line", () => {
    const folder = path.resolve("proj");
    const doc = { project: { folder }, problems: [{ key: "greeting", resource: "lib/l10n/app_de.arb" }] } as unknown as ProjectCheck;
    assert.equal(findingLine(doc, path.join(folder, "lib", "l10n", "app_de.arb"), "greeting", false), undefined);
  });

  it("resolves a relative file against the workspace and refuses missing input", () => {
    const ws = path.resolve("ws");
    assert.deepEqual(openFindingTarget({ file: "l10n/app_de.arb", key: "k" }, ws, t),
      { file: path.join(ws, "l10n/app_de.arb"), key: "k" });
    // The hub's line passes through; anything but a whole positive number is dropped.
    assert.deepEqual(openFindingTarget({ file: "l10n/app_de.arb", key: "k", line: 4 }, ws, t),
      { file: path.join(ws, "l10n/app_de.arb"), key: "k", line: 4 });
    for (const line of [0, -1, 1.5, "4", null]) {
      assert.deepEqual(openFindingTarget({ file: "l10n/app_de.arb", key: "k", line }, ws, t),
        { file: path.join(ws, "l10n/app_de.arb"), key: "k" });
    }
    assert.ok("error" in openFindingTarget({ file: "a.json" }, ws, t));
    assert.ok("error" in openFindingTarget({ file: "a.json", key: "k" }, null, t));
  });

  it("opens only a known page", () => {
    assert.equal(showPageTarget({ page: "problems" }, PAGE_IDS, t), "problems");
    const bad = showPageTarget({ page: "../x" }, PAGE_IDS, t);
    assert.ok(typeof bad !== "string" && bad.error.includes("problems"));
  });
});

describe("proposal review", () => {
  it("says what the agent wants, with the proposed value in full", () => {
    const item = proposalItem({ request_id: "a-1", tool: "set_value", project: "app", client: "Claude Code",
      created_at: "2026-11-30T12:00:00Z", arguments: { key: "save", locale: "de", value: "Speichern" } }, t);
    assert.equal(item.label, "Set save [de] in app");
    assert.match(item.detail, /New value: Speichern/);
    assert.match(item.detail, /Proposed by Claude Code/);
    const job = proposalItem({ request_id: "a-2", tool: "start_translation_job", project: "app",
      arguments: { locales: ["de", "fr"] } }, t);
    assert.equal(job.label, "Translate app into de, fr");
    assert.equal(job.id, "a-2");
  });

  it("reports each decision", () => {
    assert.match(decisionText({ state: "queued", job_id: "j-1" }, t), /Activity queue/);
    assert.match(decisionText({ state: "rejected" }, t), /Nothing changed/);
    assert.match(decisionText({ state: "refused", problems: ["blocked"] }, t), /blocked/);
  });
});
