/*
 * Save Diagnostics (diagnosticsDump.ts, diagnosticsParts.ts): both files hold every section, valid JSON whatever the
 * values are, no secret, and a named reason for everything that is not in them. Real files in a temp folder, no editor.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { beforeEach, describe, it } from "node:test";

import { CHECK_KINDS, CheckKind, CheckResult } from "../../src/checks/types";
import { DumpPart, saveDiagnostics } from "../../src/diagnosticsDump";
import { ChecksOf, checkParts, environmentPart, gitPart, readMissing, settingKeys, whatFailed } from "../../src/diagnosticsParts";
import type { RunState } from "../../src/screens/protocol";

// A section holds whatever the tool knows, so the test reads it untyped.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;

/** What a saved JSON file looks like to a reader. */
interface Saved {
  parts: Record<string, { title: string; data?: Any; error?: string }>;
  files: { path: string; role: string; size: number; lines?: string[]; leftOut?: string; left_out_bytes?: number }[];
  folders_counted: { path: string; files: number; bytes: number }[];
}

let dir = "";

/** Save the given parts and read both files back. */
async function save(parts: DumpPart[], over: Partial<Parameters<typeof saveDiagnostics>[0]> = {}): Promise<{ json: Saved; md: string; raw: string; result: Awaited<ReturnType<typeof saveDiagnostics>> }> {
  const result = await saveDiagnostics({ reports: path.join(dir, "reports"), now: new Date(2027, 0, 2, 9, 5, 7), env: {}, parts, folders: [], ...over });
  const raw = fs.readFileSync(result.json, "utf8");
  return { json: JSON.parse(raw) as Saved, md: fs.readFileSync(result.markdown, "utf8"), raw, result };
}

/** A part from a plain value. */
const part = (id: string, data: unknown): DumpPart => ({ id, title: `Title ${id}`, read: () => data });

/** Checks with the given results. */
function checks(results: Partial<Record<CheckKind, Partial<CheckResult>>>, over: Partial<ChecksOf> = {}): ChecksOf {
  return { get: (kind: CheckKind) => (results[kind] as CheckResult) ?? null, isRunning: () => false, runningSince: () => null, progress: () => null,
    step: () => null, stopped: () => null, isStale: () => false, deferred: () => false, blockedBy: () => null, request: () => undefined,
    onResult: () => ({ dispose: () => undefined }), ...over } as ChecksOf;
}

describe("Save Diagnostics", () => {
  beforeEach(() => { dir = fs.mkdtempSync(path.join(os.tmpdir(), "diagnostics-")); });

  it("writes one JSON and one Markdown file in the day's folder, with every section in both", async () => {
    const { json, md, result } = await save([part("a", { n: 1 }), part("b", [1, 2])]);
    assert.match(result.json.replace(/\\/g, "/"), /reports\/20270102\/20270102_090507_diagnostics\.json$/);
    assert.equal(result.markdown, result.json.replace(/json$/, "md"));
    assert.equal(fs.existsSync(result.json.replace(/json$/, "log")), false, "the reserved log file is gone");
    assert.deepEqual(json.parts.a.data, { n: 1 });
    assert.deepEqual(json.parts.b.data, [1, 2]);
    assert.ok(md.includes("## Title a") && md.includes("## Title b") && md.includes(result.json));
  });

  it("keeps going when a section throws, and says which one and why", async () => {
    const { json, md, result } = await save([{ id: "bad", title: "Bad one", read: () => Promise.reject(new Error("no helper")) }, part("good", "yes")]);
    assert.equal(json.parts.bad.error, "no helper");
    assert.equal(json.parts.good.data, "yes");
    assert.deepEqual(result.failed, ["Bad one"]);
    assert.ok(md.includes("could not be read: Bad one"));
  });

  it("writes valid JSON for circles, maps, errors, functions and throwing getters", async () => {
    const circle: Record<string, unknown> = { name: "c", map: new Map([["k", new Set([1])]]), fn: () => 1, big: BigInt(5), nan: NaN, none: undefined, err: new Error("x") };
    circle.self = circle;
    Object.defineProperty(circle, "trap", { enumerable: true, get: () => { throw new Error("trapped"); } });
    const { json } = await save([part("odd", circle)]);
    const d = json.parts.odd.data;
    assert.deepEqual([d.map, d.big, d.nan, d.err.error, d.trap.error], [{ k: [1] }, "5", "NaN", "x", "trapped"]);
    assert.deepEqual(d.self, { same_as: "parts.odd.data" });
    assert.ok(!("fn" in d) && !("none" in d));
  });

  it("holds every row of a long list in the JSON, once, and a counted cut in the Markdown", async () => {
    const rows = Array.from({ length: 30_000 }, (_, i) => ({ id: `row${i}`, text: "x" }));
    const { json, md } = await save([part("check", { rows }), part("screen", { rows })]);
    assert.equal(json.parts.check.data.rows.length, 30_000);
    assert.deepEqual(json.parts.screen.data.rows, { same_as: "parts.check.data.rows" });
    assert.ok(md.includes("29,985 more in the JSON file"));
    assert.ok(md.length < 20_000);
  });

  it("removes secrets from values, names, files and the environment, and never reads a key store", async () => {
    const key = `sk-ant-${"a1B2".repeat(8)}`;
    // Put together here, so no key-shaped text is in the repository.
    const hidden = ["env", "hidden", "value9"].join("");
    const session = ["abcd", "efgh", "1234"].join("");
    const data = path.join(dir, "data");
    fs.mkdirSync(data);
    fs.writeFileSync(path.join(data, "keys.dpapi"), "sealed-key-bytes");
    fs.writeFileSync(path.join(data, "session.json"), JSON.stringify({ port: 1, token: session }));
    fs.writeFileSync(path.join(data, "a.log"), `used ${key}\n\u001b[31mred\u001b[0m\n${hidden}\n`);
    const { json, md, raw } = await save([part("v", { token: "short", apiKey: "abc", key: "home.title", [key]: 1, url: "http://joe:pw1@proxy:80/x", text: key }),
      environmentPart({ OLLAMA_HOST: "h", MY_TOKEN: hidden, HTTPS_PROXY: "http://u:p@host" })],
    { env: { MY_TOKEN: hidden }, folders: [{ role: "data", folder: data }] });
    for (const text of [raw, md]) {
      for (const secret of [key, session, hidden, "sealed-key-bytes", "joe:pw1", "u:p@", "\"short\"", "\"abc\""]) {
        assert.ok(!text.includes(secret), `${secret} was written`);
      }
    }
    assert.equal(json.parts.v.data.key, "home.title", "the ID of a text is no secret");
    assert.deepEqual(json.parts.environment.data.other_names, ["MY_TOKEN"]);
    assert.equal(json.files.find((f) => f.path.endsWith("keys.dpapi"))?.leftOut, "holds keys or secrets");
    assert.equal(json.files.find((f) => f.path.endsWith("a.log"))?.lines?.[1], "red");
  });

  it("holds every text file in full, once, and names what it leaves out", async () => {
    const data = path.join(dir, "data");
    fs.mkdirSync(path.join(data, "models", "deep"), { recursive: true });
    fs.mkdirSync(path.join(data, "logs"));
    fs.writeFileSync(path.join(data, "models", "deep", "m.gguf"), "12345");
    fs.writeFileSync(path.join(data, "memory.sqlite"), "binary");
    fs.writeFileSync(path.join(data, "logs", "run.log"), Array.from({ length: 500 }, (_, i) => `line ${i} é`).join("\r\n"));
    fs.writeFileSync(path.join(data, "20270101_000000_diagnostics.json"), "{}");
    const { json, md, result } = await save([], { folders: [{ role: "data", folder: data }, { role: "logs", folder: path.join(data, "logs") }, { role: "gone", folder: path.join(dir, "gone") }] });
    assert.deepEqual(json.folders_counted.map((f) => [path.basename(f.path), f.files, f.bytes]), [["models", 1, 5]]);
    const log = json.files.filter((f) => f.path.endsWith("run.log"));
    assert.equal(log.length, 1);
    assert.deepEqual([log[0].lines?.length, log[0].lines?.[499]], [500, "line 499 é"]);
    assert.equal(json.files.find((f) => f.path.endsWith("memory.sqlite"))?.leftOut, "not a text file");
    assert.equal(json.files.find((f) => f.path.endsWith("_diagnostics.json"))?.leftOut, "an earlier diagnostics file");
    assert.equal(result.files, 1);
    assert.ok(md.includes("line 499 é") && !md.includes("line 400 é"));
  });

  it("puts what failed first in the Markdown, with reasons and logs", async () => {
    const found = whatFailed(checks({ project: { ok: false, at: "2027-01-02T01:00:00Z", error: { line: "It broke.", log: "/r/x.log", cause: { code: "no_python", facts: {} } } }, pc: { ok: true } }),
      [{ id: "1", label: "Translate", phase: "failed", endedAt: "2027-01-02T02:00:00Z", summary: "No model." } as RunState, { id: "2", label: "Fine", phase: "done" } as RunState],
      [{ job_id: "j1", state: "failed", project: "p", locales: [], done: 0, failed: 1, total: 1 }]);
    assert.deepEqual(found.map((f) => f.what), ["Run Translate", "Check project", "Helper job j1"]);
    const { md } = await save([part("first", 1), { id: "what_failed", title: "What failed", read: () => found }]);
    assert.ok(md.indexOf("No model.") < md.indexOf("## Title first"));
    assert.ok(md.includes("It broke. | cause: no_python {} | log: /r/x.log"));
  });

  it("has a section for every check, also one that never ran", async () => {
    const { json } = await save(checkParts(checks({ pc: { ok: true, data: { gpu: "x" } } })));
    assert.deepEqual(Object.keys(json.parts), CHECK_KINDS.map((k) => `check_${k}`));
    assert.equal(json.parts.check_pc.data.result.data.gpu, "x");
    assert.equal(json.parts.check_project.data.never_ran, true);
  });

  it("runs the quick checks that never ran, waits for them, and leaves the long ones alone", async () => {
    const asked: string[] = [];
    const busy = new Set<string>();
    let tell: (r: CheckResult) => void = () => undefined;
    const c = checks({ pc: { ok: true } }, { request: (kind) => { asked.push(`${kind} after ${[...busy].join() || "none"}`); busy.add(kind);
      setTimeout(() => { busy.delete(kind); tell({ kind } as CheckResult); }, 5); },
    isRunning: (kind) => busy.has(kind), onResult: (cb) => { tell = cb; return { dispose: () => undefined }; } });
    await readMissing(c, [{ kind: "prereq" }, { kind: "pc" }, { kind: "project", heavy: true }, { kind: "keys" }], 5000);
    // The setup check has answered before the others are asked for, since they cannot start without it.
    assert.deepEqual([asked, busy.size], [["prereq after none", "keys after none"], 0]);
    // A check that never answers is given up after the limit.
    await readMissing(checks({}, { isRunning: () => true }), [{ kind: "keys" }], 10);
  });

  it("reads Git without a project and with a failing command, and lists the settings of both manifest forms", async () => {
    assert.equal(await gitPart(async () => { throw new Error("never"); }, null).read(), "no project is open");
    const answer = await gitPart(async (args) => (args[0] === "status" ? { code: 0, stdout: "## main\n M a\n", stderr: "", reason: "exit" }
      : { code: 128, stdout: "", stderr: "not a repository\n", reason: "exit" }) as never, "/p").read() as Record<string, unknown>;
    assert.deepEqual(answer.status, ["## main", " M a"]);
    assert.deepEqual(answer.version, { failed: "exit", code: 128, message: "not a repository" });
    assert.deepEqual(settingKeys({ properties: { a: {} } }), ["a"]);
    assert.deepEqual(settingKeys([{ properties: { a: {} } }, { properties: { b: {} } }]), ["a", "b"]);
  });
});
