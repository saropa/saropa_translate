/*
 * A page run: a streamed (slow) child, every way it can end, and the plain summary of its output.
 * The children are this Node with a small inline script: no Python, no hub folder, no socket.
 */
import * as assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, it } from "node:test";

import { notIgnored, redact, writeLog } from "../../src/logFile";
import { confirms, decide, PreviewState, valuesKey } from "../../src/pageGate";
import { renderPage } from "../../src/pageRender";
import { defaults, page, pages } from "../../src/pageSpecs";
import { ProgressReader, findingsSummary, stripAnsi, summarize } from "../../src/runReport";
import { RunOptions, RunResult, startRun } from "../../src/runner";
import { EXTENSION, PageHarness, bundle, data, pageCatalog, t, text as textOf } from "./helpers";
import { Bridge } from "../../src/bridge";
import { FileBackend } from "../../src/fallback";

const opts = (over: Partial<RunOptions> = {}): RunOptions =>
  ({ env: process.env as Record<string, string>, cwd: process.cwd(), timeoutMs: 20_000, ...over });
const node = (script: string, over: Partial<RunOptions> = {}) => startRun(process.execPath, ["-e", script], opts(over));
/** A child that prints, waits, and prints again. */
const SLOW = "console.log('first'); setTimeout(() => console.log('second'), 400)";

/** A finished run with this output and exit code. */
const ended = (output: string, code: number | null = 0, over: Partial<RunResult> = {}): RunResult =>
  ({ reason: "exit", code, signal: null, error: "", output, truncated: false, ...over });
const build = { action: "build.full", label: "Check and test", script: "build" as const, elapsedMs: 1000 };
const SUMMARY = (a: string, b: string) => `[build] summary (full):\n  check  ${a}      1.2 s\n  test   ${b}      70.0 s\n`;

describe("streamed child", () => {
  it("passes output on while the child still runs", async () => {
    const seen: string[] = [];
    let finished = false;
    const run = node(SLOW, { onData: (c) => seen.push(`${c.trim()}:${finished}`) });
    const result = await run.done;
    finished = true;
    assert.deepEqual(seen, ["first:false", "second:false"]);
    assert.deepEqual([result.reason, result.code], ["exit", 0]);
  });

  it("settles with a reason on start failure, non-zero exit, time limit and cancel", async () => {
    const missing = await startRun("no-such-program-xyz", [], opts()).done;
    assert.equal(missing.reason, "spawn");
    assert.ok(missing.error);
    const thrown = await startRun("x", [], opts({ spawn: () => { throw new Error("boom"); } })).done;
    assert.deepEqual([thrown.reason, thrown.error], ["spawn", "boom"]);
    assert.equal((await node("process.exit(3)").done).code, 3);
    assert.equal((await node("setTimeout(() => {}, 60000)", { timeoutMs: 200 }).done).reason, "timeout");
    const run = node("setTimeout(() => {}, 60000)");
    setTimeout(() => run.cancel(), 200);
    assert.equal((await run.done).reason, "cancel");
  });

  it("keeps the newest output past the size limit without stopping the child", async () => {
    const result = await node("process.stdout.write('a'.repeat(5000) + 'END')", { maxChars: 100 }).done;
    assert.deepEqual([result.code, result.truncated, result.output.length], [0, true, 100]);
    assert.ok(result.output.endsWith("END"));
  });

  it("ends when the child exits although its own child still holds the output", async () => {
    const script = "require('child_process').spawn(process.execPath, ['-e', 'setTimeout(()=>{}, 8000)'], "
      + "{ stdio: 'inherit', detached: true }).unref()";
    const started = Date.now();
    const result = await node(script, { graceMs: 200 }).done;
    assert.equal(result.code, 0);
    assert.ok(Date.now() - started < 6000);
  });
});

describe("progress and summary", () => {
  it("reads steps, suites and test counts as they stream, with no estimate", () => {
    const reader = new ProgressReader(t);
    reader.push("[build] step 2 of 2: test (started 1:00 PM)\n[test] suite 3 of 6: hub (x)\ntest_a (m.C.test_a) ... ");
    const p = reader.push("ok\n");
    assert.deepEqual([p.done, p.total, p.percent, p.tests], [2, 6, 66, 1]);
    assert.ok(p.step.includes("hub"));
  });

  it("a passing run is Passed even when its tests print FAIL tables and color codes", () => {
    const log = "\u001b[32mok\u001b[0m\nFAIL: 1 problem(s)\n" + SUMMARY("PASS", "PASS");
    const s = summarize(ended(log), build, t);
    assert.deepEqual([s.tone, s.failures, s.steps.map((x) => x.outcome)], ["ok", [], ["Passed", "Passed"]]);
    assert.ok(s.headline.includes("No action needed"));
    assert.equal(stripAnsi("\u001b[1ma\u001b[32mb"), "ab");
  });

  it("a failed build names the failed test and the file to open", () => {
    const log = "FAIL: 1 problem(s)\n" + "=".repeat(70) + "\nFAIL: test_x (mod.C.test_x)\n" + "-".repeat(70)
      + "\nTraceback (most recent call last):\n  File \"a/b.py\", line 7, in test_x\nAssertionError: 1 != 2\n\n"
      + "-".repeat(70) + "\nRan 3 tests in 1s\n" + SUMMARY("PASS", "FAIL");
    const s = summarize(ended(log, 3), build, t);
    assert.equal(s.tone, "bad");
    assert.equal(s.failures.length, 1);
    assert.ok(s.failures[0].includes("test_x") && s.failures[0].includes("AssertionError"));
    assert.deepEqual(s.file, { path: "a/b.py", line: 7 });
  });

  it("every other end has a plain headline, and JSON is never shown raw", () => {
    for (const reason of ["spawn", "timeout", "cancel"] as const) {
      assert.ok(summarize(ended("", null, { reason }), build, t).headline.length > 5, reason);
    }
    const s = summarize(ended('[{"key":"a.b","locale":"de"}]'), { ...build, action: "findings.list", script: "translate" }, t);
    assert.deepEqual([s.headline, s.problems, s.lines], ["Found 1 problems", true, ["key: a.b; locale: de"]]);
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
    fs.rmSync(root, { recursive: true, force: true });
  });

  it("says reports is not ignored only when git says so, and edits no .gitignore", async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "st-git-"));
    const file = writeLog(root, "x", new Date());
    // Not a repository: nothing to say.
    assert.equal(await notIgnored(root, file), false);
    execFileSync("git", ["init", "-q"], { cwd: root });
    assert.equal(await notIgnored(root, file), true);
    assert.ok(!fs.existsSync(path.join(root, ".gitignore")));
    fs.writeFileSync(path.join(root, ".gitignore"), "reports/\n");
    assert.equal(await notIgnored(root, file), false);
    fs.rmSync(root, { recursive: true, force: true });
  });

  it("the page shows the running step, then the summary and log link, never raw output", () => {
    const spec = page(t, "tool");
    const card = spec.cards[0];
    const html = (state: object) => renderPage(spec, { header: { line: "L", buttons: [] }, translationFeatures: false,
      cards: { [card.id]: { values: defaults(card), previewed: [], ...state } } }, t, "n", "c");
    const live = html({ running: { action: "build.full", started: Date.now(), progress: { step: "check", tests: 0 } } });
    assert.ok(live.includes("<progress>") && live.includes("data-cancel") && live.includes("data-started"));
    const log = ["noise line"].concat(new Array(50).fill("raw")).join("\n") + "\n" + SUMMARY("PASS", "PASS");
    const done = html({ summary: summarize(ended(log), build, t), result: { action: "build.full", line: "", ok: true, log: "P.log" } });
    assert.ok(done.includes('data-next="log">P.log</a>'));
    assert.ok(!done.includes("noise line") && !done.includes("<pre"));
  });
});

describe("no raw output, no modal, no terminal, branded", () => {
  const header = { line: "L", buttons: [] };

  it("no run action puts raw command output on its page", () => {
    const raw = new Array(60).fill("RAWSENTINEL some line").join("\n");
    for (const p of pages(t)) {
      for (const card of p.cards) {
        for (const a of card.actions.filter((x) => x.build)) {
          const script = a.id.startsWith("build.") ? "build" as const : "translate" as const;
          for (const code of [0, 1, 3]) {
            const summary = summarize(ended(raw, code), { action: a.id, label: a.label, script, elapsedMs: 1 }, t);
            const html = renderPage(p, { header, translationFeatures: true, cards: { [card.id]: { values: defaults(card),
              previewed: [], summary, result: { action: a.id, line: "", ok: false, log: "L.log" } } } }, t, "n", "c");
            assert.ok(!html.includes("RAWSENTINEL"), `${a.id} ${code}`);
          }
        }
      }
    }
  });

  it("an audit is summed up by severity, language and type", () => {
    const rows = [{ severity: "hard", locale: "de", check_id: "x" }, { severity: "soft", locale: "de", check_id: "x" }];
    const s = findingsSummary(JSON.stringify(rows), t);
    assert.deepEqual(s.lines, ["By severity: hard 1, soft 1", "By language: de 2", "Most common: x 2"]);
    assert.equal(s.problems, true);
  });

  it("a deletion waits for its inline confirm of the same values; the audit needs none", () => {
    const del = page(t, "engines").cards.flatMap((c) => c.actions).find((a) => a.id === "keys.delete")!;
    const d = decide(del, "table", { engine: "deepl" }, { project: "p", settingsDir: "", options: {} }, new PreviewState(), t, false);
    assert.ok(d.kind === "run" && d.confirm);
    const pending = { action: del.id, text: "?", key: valuesKey({ engine: "deepl" }) };
    assert.ok(confirms(pending, del.id, { engine: "deepl" }));
    assert.ok(!confirms(pending, del.id, { engine: "other" }) && !confirms(undefined, del.id, {}));
    const audit = page(t, "overview").cards[0].actions.find((a) => a.id === "audit.run")!;
    const run = decide(audit, "audit", {}, { project: "p", settingsDir: "", options: {} }, new PreviewState(), t, true);
    assert.ok(run.kind === "run" && !run.confirm);
    // Fix (W1-A): src/ now has folders (screens/, checks/, services/), which readFileSync refused;
    // the walk reads every .ts file at any depth, so the guard covers the new code too.
    const walk = (dir: string): string[] => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
      e.isDirectory() ? walk(path.join(dir, e.name)) : e.name.endsWith(".ts") ? [path.join(dir, e.name)] : []);
    const sources = walk(path.join(EXTENSION, "src")).map((f) => fs.readFileSync(f, "utf8")).join("\n");
    assert.ok(!/modal:\s*true|createTerminal|createOutputChannel/.test(sources));
    assert.equal(sources.match(/createStatusBarItem/g)?.length, 1);
  });

  it("every sidebar page and dashboard route says Saropa", async () => {
    for (const p of pages(t)) {
      const html = renderPage(p, { header, translationFeatures: false, cards: {} }, t, "n", "c");
      assert.ok(html.includes(`<title>Saropa: ${p.title}</title>`) && html.includes(">Saropa Translate</p>"), p.id);
    }
    const h = new PageHarness(new Bridge(new FileBackend(bundle("static"), data, () => pageCatalog())));
    await h.boot();
    for (const route of ["overview", "findings", "levels", "keyscan", "models", "config", "jobs", "pc", "setup"]) {
      await h.go(route);
      assert.ok(textOf(h.win.document.body).includes("Saropa"), route);
    }
  });
});
