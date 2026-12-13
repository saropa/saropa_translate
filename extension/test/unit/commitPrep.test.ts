/*
 * Line-ending normalization and the lint-baseline step test of src/git/commitPrep.ts, against temporary
 * repositories (finishRepo.ts: OS temp folder, own user, no hooks).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { after, describe, it } from "node:test";

import { AfterRunSteps } from "../../src/checks/types";
import { hasBaselineStep, normalizeLineEndings } from "../../src/git/commitPrep";
import { cleanRepos, git, run, tempRepo, write } from "./finishRepo";

after(cleanRepos);

const file = (p: string, change: "modified" | "untracked" | "deleted" = "untracked") => ({ path: p, change, tag: "fr" });

describe("normalizeLineEndings", () => {
  it("makes an untracked file LF, leaves a lone CR and a file without CRLF alone", async () => {
    const dir = await tempRepo();
    write(dir, "a.arb", "x\r\ny\rz\r\n");
    write(dir, "b.arb", "x\ny\n");
    const done = await normalizeLineEndings(run, dir, [file("a.arb"), file("b.arb")]);
    assert.deepEqual(done, ["a.arb"]);
    assert.equal(fs.readFileSync(path.join(dir, "a.arb"), "utf8"), "x\ny\rz\n");
  });

  it("leaves a file the repository stores with CRLF, and files outside the list", async () => {
    const dir = await tempRepo();
    write(dir, "crlf.arb", "x\r\ny\r\n");
    await git(dir, "add", "crlf.arb");
    await git(dir, "commit", "-q", "-m", "crlf");
    write(dir, "crlf.arb", "x\r\ny\r\nz\r\n");
    write(dir, "other.arb", "x\r\n");
    const done = await normalizeLineEndings(run, dir, [file("crlf.arb", "modified")]);
    assert.deepEqual(done, []);
    assert.equal(fs.readFileSync(path.join(dir, "other.arb"), "utf8"), "x\r\n");
  });

  it("skips non-text files, deleted files and a path that is not safe; never throws", async () => {
    const dir = await tempRepo();
    write(dir, "p.bin", "x\r\n");
    const logged: string[] = [];
    const done = await normalizeLineEndings(run, dir, [file("p.bin"), file("gone.arb", "deleted"), file("../x.arb"), file("missing.arb")],
      (l) => logged.push(l));
    assert.deepEqual(done, []);
    assert.equal(fs.readFileSync(path.join(dir, "p.bin"), "utf8"), "x\r\n");
  });
});

describe("hasBaselineStep", () => {
  const steps = (list: object[]) => ({ steps: list }) as unknown as AfterRunSteps;
  it("is true only for a before-commit step naming the baseline generator", () => {
    assert.equal(hasBaselineStep(steps([{ when: "before_commit", script: "scripts/audit/lint/lint_baseline_generate.py", command: "" }])), true);
    assert.equal(hasBaselineStep(steps([{ when: "after", script: "lint_baseline_generate.py", command: "" }])), false);
    assert.equal(hasBaselineStep(steps([{ when: "before_commit", script: null, command: "regen" }])), false);
    assert.equal(hasBaselineStep(null), false);
  });
});
