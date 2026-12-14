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
import { DEFAULT_GATE, gateOptionsOf, parseGate, setGateOptions } from "../../src/screens/tabs/gateOptions";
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
      // A guard call may be answered for its target ("guard status merge") before the answer given for every target.
      const target = args[3] === "--target" ? args[4] : "";
      const key = args[0] === "guard" ? `guard ${args[2]}` : args[0];
      return Promise.resolve(answer(answers[`${key} ${target}`.trim()] ?? answers[key] ?? null));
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

  it("lists the logs in dated day folders beside the flat files, with what each says of itself", () => {
    const fsx: ReportsFs = {
      ...folder(["report.html"]),
      dated: () => [{ name: "20261210/20261210_090000_translate_run.log", mtime: Date.UTC(2026, 11, 10) },
        { name: "20261210/20261210_080000_helper.log", mtime: Date.UTC(2026, 11, 9) }],
      describe: (file) => ({ path: file, name: path.basename(file), what: file.includes("helper") ? "Background helper" : "Translating",
        project: null, at: "", size: 1, outcome: file.includes("helper") ? "ended" : "running", code: null, cause: null }),
    };
    const result = listFiles(PROJECT, fsx);
    assert.deepEqual(result.files.map((f) => [f.name, f.label, f.outcome]), [
      ["20261210/20261210_090000_translate_run.log", "Translating", null],
      ["20261210/20261210_080000_helper.log", "Background helper", "failed"],
      ["report.html", null, null]]);
  });

  it("asks the commit check and the README table read only, previewing the opposite change", async () => {
    const { ctx, calls } = context({ "guard status": "guard.installed", "guard remove": "guard.installed",
      coverage_report: "coverage-readme.preview" });
    const data = await runReports(ctx, folder(["report.html"]));
    // The last call is the release check under the standard rules (no gate flag is passed by default).
    // The publish check's status follows (findings surfacing item 6); an answer without the publish target
    // (an older tool) asks for no preview.
    assert.deepEqual(calls, [["guard", PROJECT, "status", "--json"], ["guard", PROJECT, "remove", "--preview", "--json"],
      ["guard", PROJECT, "status", "--target", "publish", "--json"],
      // The merge check's status follows; an answer that is not the merge target (an older tool) asks for no preview.
      ["guard", PROJECT, "status", "--target", "merge", "--json"],
      ["coverage_report", "--readme", "--project", PROJECT, "--preview", "--json"],
      ["catalog_check", PROJECT, "--format", "json"]]);
    // A tool that prints nothing for the gate leaves it unknown, never "nothing blocks".
    assert.equal(data.gate, null);
    assert.deepEqual(data.gateOptions, { everyProblem: false, missing: false, orphans: false });
    assert.equal(data.folder, path.join(PROJECT, "reports"));
    assert.equal(data.toolReports, path.join(TOOL, "reports"));
    assert.equal(data.guard?.installed, true);
    assert.equal(data.readme?.file, "README.md");
  });

  it("reads the merge check's state and previews its opposite change (Check Before Every Merge)", async () => {
    const { ctx, calls } = context({ "guard status": "guard.installed", "guard remove": "guard.installed",
      "guard status merge": "guard.merge.absent", "guard install merge": "guard.merge.absent" });
    const data = await runReports(ctx, folder(["report.html"]));
    assert.deepEqual(calls.filter((c) => c.includes("merge")), [["guard", PROJECT, "status", "--target", "merge", "--json"],
      ["guard", PROJECT, "install", "--target", "merge", "--preview", "--json"]]);
    assert.equal(data.merge?.target, "merge");
    assert.equal(data.mergeChange?.preview?.file, ".git/hooks/pre-merge-commit");
  });

  it("an older tool's answer for the merge target (no target field) asks for no preview and leaves the merge check unread", async () => {
    const { ctx, calls } = context({ "guard status": "guard.installed", "guard remove": "guard.installed" });
    const data = await runReports(ctx, folder(["report.html"]));
    // The same document answered the merge status, but it is not the merge target's: no second merge call.
    assert.equal(calls.filter((c) => c.includes("merge")).length, 1);
    assert.equal(data.mergeChange, null);
  });

  it("keeps the files when a command answers nothing, and reads the tool's folder for a protected project", async () => {
    const { ctx, calls } = context({});
    const fsx = folder(["report.md"], true);
    const data = await runReports(ctx, fsx);
    assert.equal(data.guard, null);
    assert.equal(data.guardChange, null);
    assert.equal(data.readme, null);
    // Without a status there is no change to preview: the publish and merge statuses, the README preview and the release
    // check remain.
    assert.equal(calls.length, 5);
    assert.equal(data.publishChange, null);
    assert.equal(data.files.length, 1);
    assert.deepEqual(fsx.listed, [path.join(TOOL, "reports")]);
  });
});

describe("reports check: the release check rules", () => {
  const ok = JSON.stringify({ schema: "catalog-check.v1", ok: false, checked: 4,
    counts: { failing: 2, missing: 1, orphans: 0, repeated: 0 } });
  /** The gate's own answer: exit 1 (something would block) with the document on stdout. */
  const gateAnswer = (): CliResult => ({ code: 1, stdout: ok, stderr: "", json: JSON.parse(ok), reason: "exit" });

  it("passes each ticked rule to catalog_check and reads the document it prints on exit 1", async () => {
    const dir = path.resolve("gate_project");
    setGateOptions(dir, { everyProblem: true, missing: true, orphans: true });
    const calls: string[][] = [];
    const ctx = { project: { name: "g", folder: dir }, repo: TOOL, python: ["py"], cli: (args: string[]) => {
      calls.push(args);
      return Promise.resolve(args[0] === "catalog_check" ? gateAnswer() : answer(null));
    } } as unknown as CheckContext;
    const data = await runReports(ctx, folder([]));
    assert.deepEqual(calls.find((c) => c[0] === "catalog_check"),
      ["catalog_check", dir, "--format", "json", "--fail-on", "any", "--fail-on-missing", "--fail-on-orphans"]);
    assert.equal(data.gate?.ok, false);
    assert.equal(data.gate?.counts.failing, 2);
    assert.deepEqual(data.gateOptions, { everyProblem: true, missing: true, orphans: true });
    // Another project keeps the standard rules.
    assert.deepEqual(gateOptionsOf(path.resolve("other_project")), DEFAULT_GATE);
  });

  it("refuses a document that is not catalog-check.v1 or has a count that is not a number", () => {
    assert.equal(parseGate({ schema: "other", ok: true, checked: 1, counts: {} }), null);
    assert.equal(parseGate({ schema: "catalog-check.v1", ok: true, checked: 1,
      counts: { failing: "0", missing: 0, orphans: 0, repeated: 0 } }), null);
    assert.equal(parseGate(null), null);
    assert.equal(parseGate(JSON.parse(ok))?.counts.missing, 1);
  });

  it("reads the critical settings count; an older tool without it counts none, a bad one is refused", () => {
    // Findings surfacing item 5: critical project setting notes stop the release check too.
    const base = { schema: "catalog-check.v1", ok: false, checked: 1, counts: { failing: 0, missing: 0, orphans: 0, repeated: 0 } };
    assert.equal(parseGate({ ...base, counts: { ...base.counts, settings: 2 } })?.counts.settings, 2);
    assert.equal(parseGate(base)?.counts.settings, 0);
    assert.equal(parseGate({ ...base, counts: { ...base.counts, settings: "1" } }), null);
  });
});
