/*
 * Agent access in VS Code (WS25 task 5): the MCP server definition handed to VS Code, the two
 * editor tools' input handling, and the proposal review texts. Fakes only: no VS Code, no process.
 */
import assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import {
  MCP_PROVIDER_ID, OPEN_FINDING_TOOL, SHOW_PAGE_TOOL, decisionText, keyLine, openFindingTarget, proposalItem, serverSpec,
  showPageTarget,
} from "../../src/agents";
import { SETTINGS_ENV } from "../../src/paths";
import { EXTENSION, t } from "./helpers";

const manifest = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8"));
/** The sidebar's page ids, read from its source (sidebar.ts imports "vscode", which tests cannot load). */
const PAGE_IDS: string[] = JSON.parse(`[${/PAGE_IDS: readonly PageId\[\] = \[([^\]]*)\]/
  .exec(fs.readFileSync(path.join(EXTENSION, "src", "sidebar.ts"), "utf8"))![1]}]`);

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
    // The page tool lists exactly the sidebar's pages.
    const pages = contributes.languageModelTools[1].inputSchema.properties.page.enum;
    assert.deepEqual(pages, [...PAGE_IDS]);
  });
});

describe("editor tools", () => {
  it("finds the key's line, not a value with the same text", () => {
    const text = '{\n  "hello": "greeting",\n  "greeting": "Hi"\n}\n';
    assert.equal(keyLine(text, "greeting"), 2);
    assert.equal(keyLine(text, "hello"), 1);
    assert.equal(keyLine(text, "absent"), -1);
  });

  it("resolves a relative file against the workspace and refuses missing input", () => {
    const ws = path.resolve("ws");
    assert.deepEqual(openFindingTarget({ file: "l10n/app_de.arb", key: "k" }, ws, t),
      { file: path.join(ws, "l10n/app_de.arb"), key: "k" });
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
    assert.match(decisionText({ state: "queued", job_id: "j-1" }, t), /j-1/);
    assert.match(decisionText({ state: "rejected" }, t), /Nothing changed/);
    assert.match(decisionText({ state: "refused", problems: ["blocked"] }, t), /blocked/);
  });
});
