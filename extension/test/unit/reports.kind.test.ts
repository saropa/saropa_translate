/*
 * Check kind "reports": which files are listed, what a log's first lines say, and which read-only
 * commands are asked.
 *
 * Isolation (repo rule 2): the folder is a fake and the CLI answers come from repository fixtures;
 * nothing is read from a project and no process is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { MAX_FILES, ReportsFs, listFiles, readLogHead, runReports } from "../../src/checks/kinds/reports";
import { CheckContext, CliResult } from "../../src/checks/types";
import { FIXTURES } from "./helpers";

const PROJECT = path.resolve("my_app");
const TOOL = path.resolve("tool");

/** A CLI answer holding one contract fixture, or nothing. */
function answer(name: string | null): CliResult {
  const json = name ? JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", `${name}.json`), "utf8")) : null;
  return { code: name ? 0 : 2, stdout: "", stderr: "", json, reason: "exit" };
}

/** A fake folder: file names with write times, newest last. */
function folder(names: string[], isProtected = false): ReportsFs & { listed: string[] } {
  const listed: string[] = [];
  return {
    listed,
    list: (dir) => { listed.push(dir); return names.map((name, i) => ({ name, mtime: Date.UTC(2026, 10, 1) + i * 1000 })); },
    head: () => "Writing the report\ntranslate report\nstarted x\nended exit 0\n",
    isProtected: () => isProtected,
  };
}

/** A check context whose CLI answers by command. */
function context(answers: Record<string, string | null>): { ctx: CheckContext; calls: string[][] } {
  const calls: string[][] = [];
  const ctx = { project: { name: "my_app", folder: PROJECT }, repo: TOOL, python: ["py"],
    cli: (args: string[]) => {
      calls.push(args);
      const key = args[0] === "guard" ? `guard ${args[2]}` : args[0];
      return Promise.resolve(answer(answers[key] ?? null));
    } } as unknown as CheckContext;
  return { ctx, calls };
}

describe("reports check", () => {
  it("reads a run log's label and outcome, and says nothing about an unknown first line", () => {
    const log = (end: string) => `Writing the report\ntranslate report\nstarted x\nended ${end}\n`;
    assert.deepEqual(readLogHead(log("exit 0")), { label: "Writing the report", outcome: "done" });
    assert.equal(readLogHead(log("exit 1")).outcome, "failed");
    assert.equal(readLogHead(log("cancel ")).outcome, "stopped");
    assert.equal(readLogHead(log("timeout ")).outcome, "failed");
    assert.deepEqual(readLogHead("check project\nboom"), { label: null, outcome: "check_failed" });
    assert.deepEqual(readLogHead("py -3 translate.py audit"), { label: null, outcome: null });
  });

  it("lists only the tool's own files, newest first, up to the limit", () => {
    const logs = Array.from({ length: 9 }, (_x, i) => `2026110${i}_000000_saropa_translate.log`);
    const result = listFiles(PROJECT, folder(["notes.txt", "report.html", ...logs, "report.json"]));
    assert.equal(result.total, 11);
    assert.equal(result.files.length, MAX_FILES);
    assert.equal(result.files[0].name, "report.json");
    assert.equal(result.files[0].type, "data");
    assert.equal(result.files[0].outcome, null);
    assert.equal(result.files[1].type, "log");
    assert.ok(!result.files.some((f) => f.name === "notes.txt"));
  });

  it("asks the commit check and the README table read only, previewing the opposite change", async () => {
    const { ctx, calls } = context({ "guard status": "guard.installed", "guard remove": "guard.installed",
      coverage_report: "coverage-readme.preview" });
    const data = await runReports(ctx, folder(["report.html"]));
    assert.deepEqual(calls, [["guard", PROJECT, "status", "--json"], ["guard", PROJECT, "remove", "--preview", "--json"],
      ["coverage_report", "--readme", "--project", PROJECT, "--preview", "--json"]]);
    assert.equal(data.folder, path.join(PROJECT, "reports"));
    assert.equal(data.toolReports, path.join(TOOL, "reports"));
    assert.equal(data.guard?.installed, true);
    assert.equal(data.readme?.file, "README.md");
  });

  it("keeps the files when a command answers nothing, and reads the tool's folder for a protected project", async () => {
    const { ctx, calls } = context({});
    const fsx = folder(["report.md"], true);
    const data = await runReports(ctx, fsx);
    assert.equal(data.guard, null);
    assert.equal(data.guardChange, null);
    assert.equal(data.readme, null);
    // Without a status there is no change to preview.
    assert.equal(calls.length, 2);
    assert.equal(data.files.length, 1);
    assert.deepEqual(fsx.listed, [path.join(TOOL, "reports")]);
  });
});
