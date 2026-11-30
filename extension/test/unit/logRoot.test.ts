/*
 * Where logs go (logFile.logRoot). Defect: with saropa_lints open, a "Check Qwen" run wrote its log
 * into the protected project. Isolation: no process is started and nothing is written.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LogPlace, isProtectedFolder, logRoot } from "../../src/logFile";

const place = (over: Partial<LogPlace> = {}): LogPlace =>
  ({ project: "P", tool: "T", data: "D", isProtected: () => false, ...over });

describe("log folder", () => {
  it("project work logs into the project", () => {
    for (const about of ["overview", "problems", "reports", "translate", "review", "project"]) {
      assert.equal(logRoot(about, place()), "P", about);
    }
  });

  it("engine and PC checks always log into the tool's folder, without asking about the project", () => {
    const never = (): boolean => { throw new Error("asked"); };
    for (const about of ["engines", "settings", "benchmark", "tool", "projects", "prereq", "keys", "pc", "bench"]) {
      assert.equal(logRoot(about, place({ isProtected: never })), "T", about);
    }
  });

  it("a protected project logs into the tool's folder; without one, the data folder", () => {
    assert.equal(logRoot("overview", place({ isProtected: () => true })), "T");
    assert.equal(logRoot("overview", place({ tool: null, isProtected: () => true })), "D");
    assert.equal(logRoot("overview", place({ project: null })), "T");
  });

  it("the rule is Python's: exit 0 writable, anything else protected, asked once per definite answer", () => {
    let calls: string[][] = [];
    const answer = (status: number) => (file: string, args: string[]) => {
      calls.push([file, ...args]);
      if (status) {
        throw Object.assign(new Error("exit"), { status });
      }
    };
    assert.equal(isProtectedFolder("open", "T1", ["py", "-3"], answer(0)), false);
    assert.equal(isProtectedFolder("open", "T1", ["py", "-3"], answer(3)), false);
    assert.equal(calls.length, 1);
    assert.ok(calls[0][3].endsWith("target_paths.py") && calls[0][4] === "open", calls[0].join(" "));
    assert.equal(isProtectedFolder("closed", "T1", ["py"], answer(3)), true);
    // No Python or a broken tool: protected, and asked again next time.
    calls = [];
    assert.equal(isProtectedFolder("unknown", "T1", ["py"], answer(1)), true);
    assert.equal(isProtectedFolder("unknown", "T1", ["py"], answer(0)), false);
    assert.equal(calls.length, 2);
    assert.equal(isProtectedFolder("open", null, ["py"], answer(0)), true);
  });
});
