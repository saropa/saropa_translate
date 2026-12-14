/*
 * The check kinds Audit > Overview owns: "project" (health), "history" (progress history and bad saved
 * translations) and "projconf" (project settings). Each is driven with a fake ctx.cli that answers from
 * the contract fixtures, so no Python process starts and nothing is read from a real project.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { KINDS } from "../../src/checks/kinds";
import { historyName, parseBad, parseProgress, runHistory } from "../../src/checks/kinds/history";
import { parseConfig, runProjconf } from "../../src/checks/kinds/projconf";
import { healthArgs, parseHealth, runProject } from "../../src/checks/kinds/project";
import { CheckContext, CheckFailed, CliResult } from "../../src/checks/types";
import { FIXTURES } from "./helpers";
import { customName } from "../../src/screens/tabs/projectSettings";

const FOLDER = "D:\\src\\my_app";

/** One fixture file's text. */
function text(name: string): string {
  return fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8");
}

/** A CLI answer: exit code, stdout parsed when it is JSON. */
function answer(code: number | null, stdout = "", stderr = "", reason: CliResult["reason"] = "exit"): CliResult {
  let json: unknown = null;
  try {
    json = stdout ? JSON.parse(stdout) : null;
  } catch {
    json = null;
  }
  return { code, stdout, stderr, json, reason };
}

/** A check context whose cli answers by the first argument; every call is recorded. */
function ctxWith(answers: Record<string, CliResult | (() => CliResult)>, calls: string[][] = []): CheckContext {
  return {
    project: { name: "my_app", folder: FOLDER }, repo: "T", data: path.join(FIXTURES, "no-such-data-folder"), python: ["py"],
    cli: async (args) => {
      calls.push(args);
      const key = args[0] === "projconf" ? `projconf ${args[2]}` : args[0];
      const a = answers[key];
      if (!a) {
        throw new Error("unexpected call " + args.join(" "));
      }
      return typeof a === "function" ? a() : a;
    },
    exec: async () => answer(0),
    exists: () => true,
    progress: () => undefined,
    previous: null,
  };
}

describe("check kind: project", () => {
  it("asks for an incremental check with the settings notes", () => {
    assert.deepEqual(healthArgs(FOLDER), ["health", FOLDER, "--json", "--incremental", "--doctor"]);
  });

  it("returns ok, no-files and only-English documents", async () => {
    for (const name of ["ok", "clean", "no-files", "only-english", "large"]) {
      const calls: string[][] = [];
      const doc = await runProject(ctxWith({ health: answer(0, text(`project-check.${name}.json`)) }, calls));
      assert.equal(doc.schema, "project-check.v1", name);
      assert.equal(calls[0][0], "health");
    }
  });

  it("a failed document, a usage error or a crash is a failure with one plain line", () => {
    assert.throws(() => parseHealth(answer(1, text("project-check.failed.json"))),
      (e: Error) => e instanceof CheckFailed && e.message === "A translation file cannot be read.");
    assert.throws(() => parseHealth(answer(2, "", "error: D:\\nope is not a folder\nmore")),
      // The error output is for the failure log; the screen line is fixed.
      (e: Error) => e instanceof CheckFailed && e.message === "The project check gave no result."
        && e.output.includes("is not a folder"));
    assert.throws(() => parseHealth(answer(0, "{\"schema\":\"other\"}")), CheckFailed);
    assert.throws(() => parseHealth(answer(null, "", "", "timeout")), /took too long/);
  });

  it("a failed document rides along with the failure, so its settings notes can be shown", () => {
    // The failed run still made its settings notes; they reach the scheduler as the failure's partial result.
    assert.throws(() => parseHealth(answer(1, text("project-check.failed.json"))),
      (e: Error) => e instanceof CheckFailed && (e.partial as { state?: string })?.state === "failed"
        && Array.isArray((e.partial as { settings_notes?: unknown }).settings_notes));
    // No document at all: nothing rides along.
    assert.throws(() => parseHealth(answer(2, "", "error: nope")), (e: Error) => e instanceof CheckFailed && e.partial === undefined);
  });

  it("is declared with its triggers and needs a folder", () => {
    const kind = KINDS.find((k) => k.kind === "project")!;
    assert.equal(kind.needsFolder, true);
    assert.ok(kind.triggers.startup);
    assert.ok(kind.triggers.files?.includes("**/*.arb"));
  });
});

describe("check kind: history", () => {
  it("reads the progress history and the bad saved translations", async () => {
    const calls: string[][] = [];
    const doc = await runHistory(ctxWith({ status: answer(0, text("progress-view.ok.json")),
      bad_translations: answer(0, text("bad-translations.ok.json")) }, calls));
    assert.equal(doc.name, "my_app");
    assert.equal(doc.progress?.schema, "progress-view.v1");
    assert.equal(doc.bad?.found, 2);
    assert.deepEqual(calls[0], ["status", "progress", "my_app", "--json"]);
    assert.deepEqual(calls[1], ["bad_translations", "--check", "--project", FOLDER, "--json"]);
  });

  it("declares each of its two commands as a step before it runs", async () => {
    const order: string[] = [];
    const ctx = ctxWith({ status: answer(0, text("progress-view.ok.json")), bad_translations: answer(0, text("bad-translations.ok.json")) });
    const cli = ctx.cli;
    // One list for the steps and the commands, so the order (step first, then its command) is checked.
    ctx.step = (step) => { order.push(`step ${step.index}/${step.total} ${step.id}`); };
    ctx.cli = async (args, on) => { order.push(`cli ${args[0]}`); return cli(args, on); };
    await runHistory(ctx);
    assert.deepEqual(order, ["step 1/2 progress_history", "cli status", "step 2/2 bad_translations", "cli bad_translations"]);
  });

  it("a failed bad-translations read leaves the history; a damaged history fails", async () => {
    const doc = await runHistory(ctxWith({ status: answer(0, text("progress-view.empty.json")), bad_translations: answer(2, "", "unreadable") }));
    assert.equal(doc.bad, null);
    assert.equal(parseBad({ schema: "other" }, 0), null);
    await assert.rejects(runHistory(ctxWith({ status: answer(1, "", "the history cannot be read") })), (e: Error) => e instanceof CheckFailed
      && e.message === "The progress history could not be read." && e.output === "the history cannot be read");
    assert.throws(() => parseProgress(null, 0, ""), CheckFailed);
  });

  it("uses the registered name of the folder when the tool knows it", () => {
    const registry = JSON.stringify({ projects: { "My App": { path: FOLDER } } });
    const read = (file: string) => (file.endsWith("registry.json") ? registry : null);
    assert.equal(historyName({ project: { name: "my_app", folder: FOLDER }, data: "DATA" }, read), "My App");
    assert.equal(historyName({ project: { name: "my_app", folder: FOLDER }, data: "DATA" }, () => null), "my_app");
  });

  it("follows the project check", () => {
    assert.deepEqual(KINDS.find((k) => k.kind === "history")!.triggers.after, ["project"]);
  });
});

describe("check kind: projconf", () => {
  it("reads the settings; a held copy also asks what Save would write", async () => {
    const calls: string[][] = [];
    const saved = await runProjconf(ctxWith({ "projconf show": answer(0, text("project-config.ok.json")) }, calls));
    assert.equal(saved.save_preview, null);
    assert.equal(calls.length, 1, "nothing held by the tool: no preview");
    assert.equal(saved.detected.resources[0].source, "lib/l10n/app_en.arb");
    const held = await runProjconf(ctxWith({ "projconf show": answer(0, text("project-config.unsaved.json")),
      "projconf save": answer(0, text("project-config-save.preview.json")) }, calls));
    assert.ok(held.save_preview && held.save_preview.diff.length > 0);
    assert.deepEqual(calls[2], ["projconf", FOLDER, "save", "--preview", "--json"]);
  });

  it("an unreadable settings file still gives the document; a usage error fails", () => {
    const doc = parseConfig(JSON.parse(text("project-config.failed.json")), 1, "");
    assert.ok(doc.error);
    assert.throws(() => parseConfig(null, 2, "error: not a folder"), (e: Error) => e instanceof CheckFailed
      && e.message === "The project settings could not be read." && e.output === "error: not a folder");
  });
});

describe("customName (hand-edited language names)", () => {
  const choices = ["French (France)", "French (Canada)"];
  it("is null for an empty name and for names the ticks can show", () => {
    assert.equal(customName("", choices), null);
    assert.equal(customName("French (France)", choices), null);
    assert.equal(customName("French (France) and French (Canada)", choices), null);
  });
  it("returns a name the ticks cannot express, unchanged", () => {
    assert.equal(customName("Swiss French", choices), "Swiss French");
    // One offered part plus an unknown one is custom: ticks would silently drop the unknown word.
    assert.equal(customName("French (France) and Swiss", choices), "French (France) and Swiss");
  });
});
