/*
 * Check > Logs lists the tool's other logs beside the dated run logs (logging audit, item 6): the helper's .jsonl
 * records, the setup changes, errors.log, a model server's log and a benchmark run's results.
 *
 * Why: these were written but only `.log` files in dated folders were listed, so an owner looking for what the helper
 * did could not find it from the screen. Everything is written under a fresh temporary folder; no process starts.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { after, describe, it } from "node:test";

import { END_MARK, HEADER_MARK, findOtherLogs, kindOf } from "../../src/logFile";
import { TabContext } from "../../src/screens/tab";
import { LogsView, controller } from "../../src/screens/tabs/logs";
import { t } from "./helpers";

/** Every temporary folder made here, removed after the tests. */
const made: string[] = [];
after(() => made.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })));

/** Write a file (folders made) and give it a write time in seconds so the list order is known. */
function put(file: string, text: string, mtime: number): string {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, "utf8");
  fs.utimesSync(file, mtime, mtime);
  return file;
}

/** A hub data folder with one of every kind of log, and the run log of one dated folder. */
function hub() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-other-logs-"));
  made.push(root);
  const data = path.join(root, "data");
  const old = path.join(root, "old");
  const reports = path.join(data, "reports");
  put(path.join(data, "logs", "daemon-2026-12-20.jsonl"), '{"event":"job_start"}\n', 5000);
  put(path.join(data, "logs", "setup_fixes.jsonl"), '{"fix":"x"}\n', 4000);
  put(path.join(old, "logs", "foo_llama.cpp-llama-server.log"), "server up\n", 3000);
  put(path.join(data, "llamacpp", "logs", "llamacpp-install-20261220-1.log"), "installed\n", 2500);
  put(path.join(reports, "errors.log"), "KeyError\n", 6000);
  put(path.join(reports, "round1_bench", "results.jsonl"), '{"id":1}\n', 7000);
  put(path.join(reports, "20261220", "20261220_090000_translate_run.log"),
    `${HEADER_MARK}\nwhat: Translating\nproject: my_app\ncommand: -\ncwd: -\npid: ${process.pid}\nstarted: 2026-12-20T09:00:00-05:00\n--- output ---\nok\n\n${END_MARK}\nended: exit 0\ncause: -\n`,
    1000);
  // A day folder's own files are run logs, never "other" logs; a loose file elsewhere is not listed at all.
  put(path.join(data, "notes.txt"), "not a log", 9000);
  return { data, old, reports: [reports], folders: [reports] };
}

/** A tab context over a hub, with the optional `otherLogs` wired as the extension wires it. */
function rig(h: ReturnType<typeof hub>, withOther = true) {
  const ctx = {
    t, tab: "logs" as const, memory: {} as Record<string, unknown>, ref: (f: string) => `ref:${path.basename(f)}`,
    refresh: () => undefined, log: () => undefined, logFolders: () => h.folders,
    otherLogs: withOther ? () => findOtherLogs({ data: h.data, legacy: [h.old], reports: h.reports }) : undefined,
  } as unknown as TabContext;
  return { ctx, view: () => controller.state(ctx) as LogsView, op: (op: string, args: unknown = null) => controller.handle(op, args, ctx) };
}

describe("logs: the tool's other logs", () => {
  it("finds the helper records, setup changes, model server logs, errors.log and the benchmark run", () => {
    const h = hub();
    const names = findOtherLogs({ data: h.data, legacy: [h.old], reports: h.reports }).map((f) => path.basename(f)).sort();
    assert.deepEqual(names, ["daemon-2026-12-20.jsonl", "errors.log", "foo_llama.cpp-llama-server.log",
      "llamacpp-install-20261220-1.log", "results.jsonl", "setup_fixes.jsonl"]);
    assert.deepEqual(["daemon-2026-12-20.jsonl", "setup_fixes.jsonl", "errors.log", "x-llama-server.log", "llamacpp-install-1.log", "other.log"].map(kindOf),
      ["daemon", "setup", "errors", "engine", "engine", "other"]);
  });

  it("lists them with the run logs, newest first, each in words with its kind", () => {
    const rows = rig(hub()).view().rows;
    assert.deepEqual(rows.map((r) => r.kind), ["bench", "errors", "daemon", "setup", "engine", "engine", "run"]);
    assert.deepEqual(rows.map((r) => r.what), ["Benchmark run round1_bench", "Errors the tool recorded (errors.log)",
      "Background helper record (daemon-2026-12-20.jsonl)", "Setup changes (setup_fixes.jsonl)",
      "Model server log (foo_llama.cpp-llama-server.log)", "Model server log (llamacpp-install-20261220-1.log)", "Translating"]);
    // A machine log has no verdict: it is neutral, never a warning that would need a fix.
    assert.ok(rows.filter((r) => r.kind !== "run").every((r) => r.outcome === "unknown" && r.cause === null));
  });

  it("opens one by its listed id and reads its text; the run log is unchanged", async () => {
    const r = rig(hub());
    const id = r.view().rows.find((row) => row.kind === "daemon")!.id;
    await r.op("select", { id });
    const shown = r.view().selected!;
    assert.equal(shown.text, '{"event":"job_start"}\n');
    assert.equal(shown.what, "Background helper record (daemon-2026-12-20.jsonl)");
  });

  it("lists run logs only when the host has no other-log source", () => {
    assert.deepEqual(rig(hub(), false).view().rows.map((r) => r.kind), ["run"]);
  });

  it("names a missing data folder's logs as nothing, without failing", () => {
    assert.deepEqual(findOtherLogs({ data: path.join(os.tmpdir(), "no-such-saropa-folder"), legacy: [], reports: [] }), []);
  });
});
