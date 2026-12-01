/*
 * Check kind "issues" (Audit > Issues): what is read, which answers count, and that a damaged record is
 * a failure, never an empty list (docs/contracts/issues.v1.md).
 *
 * Isolation (repo rule 2): the CLI answers come from repository fixtures; no process is started and no
 * project or tool data folder is read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { KINDS } from "../../src/checks/kinds";
import { isChange, kind, listArgs, parseIssues, runIssues } from "../../src/checks/kinds/issues";
import { CHECK_KINDS, CheckContext, CheckFailed, CliResult } from "../../src/checks/types";
import { FIXTURES } from "./helpers";

const PROJECT = path.resolve("my_app");

/** One contract fixture. */
function fixture(name: string): unknown {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", `${name}.json`), "utf8"));
}

/** A CLI answer. */
function answer(json: unknown, code: number | null = 0, reason: CliResult["reason"] = "exit"): CliResult {
  return { code, stdout: json ? JSON.stringify(json) : "", stderr: "", json, reason };
}

/** A check context whose CLI gives one answer and records the call. */
function context(result: CliResult, project: { name: string; folder: string } | null = { name: "my_app", folder: PROJECT }) {
  const calls: string[][] = [];
  const ctx = { project, cli: (args: string[]) => { calls.push(args); return Promise.resolve(result); } } as unknown as CheckContext;
  return { ctx, calls };
}

describe("issues check kind", () => {
  it("is declared once, follows the project check and needs a folder", () => {
    assert.ok((CHECK_KINDS as readonly string[]).includes("issues"));
    assert.equal(KINDS.filter((k) => k.kind === "issues").length, 1);
    assert.deepEqual(kind.triggers.after, ["project"]);
    assert.equal(kind.needsFolder, true);
  });

  it("reads every issue of the open folder, any status (the screen filters by itself)", async () => {
    const { ctx, calls } = context(answer(fixture("issues.ok")));
    const doc = await runIssues(ctx);
    assert.deepEqual(calls, [["issues", "list", PROJECT, "--json"]]);
    assert.deepEqual(listArgs(PROJECT), calls[0]);
    assert.equal(doc.issues.length, 6);
    assert.deepEqual(doc.summary, { open: 5, reopened: 1, ignored: 0, closed: 0, broken: 3, warning: 3 });
  });

  it("an ignored issue is read with its reason, and the tool's summary leaves it out of broken and warning", () => {
    const doc = parseIssues(answer(fixture("issues.ignored")));
    const ignored = doc.issues.find((i) => i.status === "ignored")!;
    assert.equal(ignored.severity, "broken");
    assert.equal(ignored.ignore_reason, "Placeholder renamed on purpose for German grammar");
    assert.deepEqual([doc.summary.ignored, doc.summary.broken], [1, 0]);
    assert.ok(isChange(fixture("issues-change.ignore")));
  });

  it("an empty record is a good answer with no issues", () => {
    const doc = parseIssues(answer(fixture("issues.empty")));
    assert.deepEqual(doc.issues, []);
  });

  it("a damaged record is a failure with the tool's own line, never an empty list", () => {
    // Exit 1 still prints the document; reading it as "no issues" would raise every old issue again.
    assert.throws(() => parseIssues(answer(fixture("issues.error"), 1)),
      (err: unknown) => err instanceof CheckFailed && err.message === "The issue database cannot be read.");
  });

  it("no document, another shape, a timeout or a start failure is a failure with a fixed line", () => {
    for (const result of [answer(null, 2), answer({ schema: "other.v1" }), answer(null, null, "timeout"), answer(null, null, "spawn")]) {
      assert.throws(() => parseIssues(result), (err: unknown) => err instanceof CheckFailed && /issue list/.test((err as Error).message));
    }
  });

  it("refuses to run without a folder", async () => {
    await assert.rejects(runIssues(context(answer(fixture("issues.ok")), null).ctx), CheckFailed);
  });

  it("tells a change answer from anything else", () => {
    assert.ok(isChange(fixture("issues-change.add")));
    assert.ok(isChange(fixture("issues-change.refused")));
    assert.ok(!isChange(fixture("issues.ok")));
    assert.ok(!isChange(null));
  });
});
