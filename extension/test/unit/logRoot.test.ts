/*
 * Where logs go (logFile.logRoot). Defect: with saropa_lints open, a "Check Qwen" run wrote its log
 * into the protected project. Also what a log file holds (no color codes, no secrets).
 *
 * Isolation: no process is started; the log file tests write only to a temporary folder.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { LogPlace, isProtectedFolder, logRoot, redact, stripAnsi, writeLog } from "../../src/logFile";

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

describe("log file", () => {
  const fake = "sk-" + "a1".repeat(12);

  it("writes reports/<date_time>_saropa_translate.log without color codes or secrets", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "st-log-"));
    const now = new Date(2026, 10, 29, 13, 5, 7);
    // Made-up values, assembled here so the repository's key guard sees no key shape.
    const named = ["abcdefgh", "12345"].join("");
    const plain = ["plain", "hidden", "value"].join("");
    const text = `\u001b[1mrun\u001b[0m\nkey ${fake}\n${"api" + "_key"}=${named}\nvalue ${plain}\n`;
    const file = writeLog(root, text, now, { MY_TOKEN: plain });
    assert.equal(file, path.join(root, "reports", "20261129_130507_saropa_translate.log"));
    const body = fs.readFileSync(file, "utf8");
    assert.ok(!body.includes("\u001b") && !body.includes(fake) && !body.includes(named) && !body.includes(plain));
    assert.ok(body.includes("run\n") && body.includes("_key=[removed]"));
    // A second run in the same second does not overwrite the first.
    assert.notEqual(writeLog(root, "x", now), file);
    assert.equal(redact("nothing secret here"), "nothing secret here");
    assert.equal(stripAnsi("\u001b[1ma\u001b[32mb"), "ab");
    fs.rmSync(root, { recursive: true, force: true });
  });
});
