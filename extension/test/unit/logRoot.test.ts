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

import { END_MARK, HEADER_MARK, LEGACY_SUFFIX, LogPlace, describeLog, findLogs, isProtectedFolder, logFolders, logRoot, openLiveLog,
  readFrom, redact, stripAnsi, writeLog } from "../../src/logFile";

const place = (over: Partial<LogPlace> = {}): LogPlace =>
  ({ project: "P", tool: "T", data: "D", isProtected: () => false, ...over });

describe("log folder", () => {
  it("project work logs into the project", () => {
    for (const about of ["overview", "problems", "reports", "translate", "review", "project"]) {
      assert.equal(logRoot(about, place()), "P", about);
    }
  });

  it("engine and PC checks always log into the hub data folder, without asking about the project", () => {
    const never = (): boolean => { throw new Error("asked"); };
    for (const about of ["engines", "settings", "benchmark", "tool", "projects", "prereq", "keys", "pc", "bench"]) {
      assert.equal(logRoot(about, place({ isProtected: never })), "D", about);
    }
  });

  it("a protected project, or no project, logs into the hub data folder", () => {
    assert.equal(logRoot("overview", place({ isProtected: () => true })), "D");
    assert.equal(logRoot("overview", place({ tool: null, isProtected: () => true })), "D");
    assert.equal(logRoot("overview", place({ project: null })), "D");
  });

  it("the Logs view reads the project's, the hub's and the tool's old reports folders; never a protected project", () => {
    assert.deepEqual(logFolders(place()), [path.join("P", "reports"), path.join("D", "reports"), path.join("T", "reports")]);
    assert.deepEqual(logFolders(place({ isProtected: () => true, tool: null })), [path.join("D", "reports")]);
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

  it("writes reports/<day>/<date_time>_<what>.log without color codes or secrets", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "st-log-"));
    const now = new Date(2026, 10, 29, 13, 5, 7);
    // Made-up values, assembled here so the repository's key guard sees no key shape.
    const named = ["abcdefgh", "12345"].join("");
    const plain = ["plain", "hidden", "value"].join("");
    const text = `\u001b[1mrun\u001b[0m\nkey ${fake}\n${"api" + "_key"}=${named}\nvalue ${plain}\n`;
    const file = writeLog(root, text, now, { MY_TOKEN: plain });
    assert.equal(file, path.join(root, "reports", "20261129", "20261129_130507_saropa_translate.log"));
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

describe("live log", () => {
  it("is on disk while the work runs, and its footer says how it ended", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "st-live-"));
    const log = openLiveLog(root, { what: "Translating German", file: "translate_run", project: "C:/p", command: "py translate.py run", pid: 4242 },
      new Date(2026, 11, 10, 9, 1, 2));
    assert.ok(log.path.endsWith(path.join("reports", "20261210", "20261210_090102_translate_run.log")), log.path);
    // A key split across two chunks is still removed: lines are redacted whole. Assembled so the key guard sees no key.
    log.write("partial s" + "k-");
    log.write("a1".repeat(12) + " done\n");
    const live = fs.readFileSync(log.path, "utf8");
    assert.ok(live.startsWith(HEADER_MARK) && live.includes("command: py translate.py run") && !live.includes("a1a1a1a1"), live);
    // Process 4242 is said to live: running; then gone: ended without a result.
    assert.equal(describeLog(log.path, () => true).outcome, "running");
    assert.equal(describeLog(log.path, () => false).outcome, "ended");
    log.close({ reason: "exit", code: 3, cause: "Ollama is not running." });
    const info = describeLog(log.path);
    assert.deepEqual([info.outcome, info.code, info.cause, info.project, info.what], ["failed", 3, "Ollama is not running.", "C:/p", "Translating German"]);
    assert.ok(fs.readFileSync(log.path, "utf8").includes(END_MARK));
    // A tail read from the end gives nothing new.
    const first = readFrom(log.path, 0);
    assert.equal(readFrom(log.path, first.next).text, "");
    fs.rmSync(root, { recursive: true, force: true });
  });

  // Fix: the sample headers above carry a pid, so they never caught that screen runs, the helper and the update
  // gave none and read as "ended" while running. These use the real header writer with no pid.
  it("a log opened without a process id reads as running while its writer lives", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "st-pid-"));
    for (const header of [{ what: "Update Extension", file: "update_extension" },
      { what: "Background helper", file: "helper", command: "py translate.py daemon serve", cwd: root }]) {
      const log = openLiveLog(root, header, new Date());
      assert.ok(fs.readFileSync(log.path, "utf8").includes(`pid: ${process.pid}\n`), header.what);
      assert.equal(describeLog(log.path).outcome, "running", header.what);
      log.close({ reason: "exit", code: 0 });
      assert.equal(describeLog(log.path).outcome, "done", header.what);
    }
    fs.rmSync(root, { recursive: true, force: true });
  });

  it("lists dated and old flat logs newest first, and nothing else", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "st-find-"));
    const reports = path.join(root, "reports");
    fs.mkdirSync(reports);
    const old = path.join(reports, `20261101_101010${LEGACY_SUFFIX}`);
    fs.writeFileSync(old, "Translating\ntranslate run\nstarted x\nended exit 0\n");
    fs.utimesSync(old, new Date(2026, 10, 1), new Date(2026, 10, 1));
    fs.writeFileSync(path.join(reports, "report.html"), "<html>");
    const fresh = writeLog(root, "check engines\nboom", new Date(2026, 11, 10), {}, "check_engines");
    assert.deepEqual(findLogs([reports, reports]), [fresh, old]);
    assert.equal(describeLog(old).outcome, "done");
    assert.equal(describeLog(fresh).outcome, "failed");
    fs.rmSync(root, { recursive: true, force: true });
  });

  it("uses the layout of scripts/.shared/log_layout.py (one layout, two twins)", () => {
    // The compiled test runs from extension/out/test/unit; the repository is four folders up.
    const py = fs.readFileSync(path.join(__dirname, "..", "..", "..", "..", "scripts", ".shared", "log_layout.py"), "utf8");
    const value = (name: string) => new RegExp(`^${name} = "([^"]*)"`, "m").exec(py)?.[1];
    assert.equal(value("REPORTS"), "reports");
    assert.equal(value("HEADER_MARK"), HEADER_MARK);
    assert.equal(value("END_MARK"), END_MARK);
    assert.equal(value("LEGACY_SUFFIX"), LEGACY_SUFFIX);
    assert.equal(value("DAY_FORMAT"), "%Y%m%d");
    assert.equal(value("STAMP_FORMAT"), "%Y%m%d_%H%M%S");
  });
});
