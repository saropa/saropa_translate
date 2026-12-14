/* The lookup service: one long-lived child, replies matched by id (fake spawn and timers). */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";
import { ChildProcess, SpawnOptions } from "node:child_process";
import { EventEmitter } from "node:events";

import { LookupClient, LookupContext, LookupService, extensionFolder } from "../../src/services/lookup";
import { OWNER_GO_ENV } from "../../src/pageGate";
import { FakeTimers } from "./fakeChild";

/** A serve child: records the request lines; the test answers them. */
class ServeChild extends EventEmitter {
  readonly written: { id: number; op: string; key: string }[] = [];
  readonly stdout = Object.assign(new EventEmitter(), { setEncoding: () => undefined });
  readonly stderr = Object.assign(new EventEmitter(), { setEncoding: () => undefined });
  readonly stdin = Object.assign(new EventEmitter(), { write: (line: string) => this.written.push(JSON.parse(line)) });
  killed = false;
  kill(): boolean {
    this.killed = true;
    return true;
  }
  answer(id: number, extra: object = {}): void {
    this.stdout.emit("data", JSON.stringify({ id, ok: true, key: "k", ...extra }) + "\n");
  }
}

const context: LookupContext = { folder: path.join("C:", "app"), repo: path.join("C:", "tool"), python: ["python"], dataOverride: "" };

/** A client over fake children. */
function make() {
  const calls: { file: string; args: string[]; options: SpawnOptions; child: ServeChild }[] = [];
  const timers = new FakeTimers();
  const client = new LookupClient({
    spawn: (file, args, options) => {
      const child = new ServeChild();
      calls.push({ file, args, options, child });
      return child as unknown as ChildProcess;
    },
    env: () => ({ [OWNER_GO_ENV]: "run-it", PATH: "p" }), timers, timeoutMs: 1000, log: () => undefined,
  });
  return { client, calls, timers };
}

describe("lookup service", () => {
  it("starts one serve child per project, without the owner go-ahead, and reuses it", async () => {
    const { client, calls } = make();
    const first = client.lookup(context, "a");
    const second = client.lookup(context, "b");
    assert.equal(calls.length, 1);
    assert.deepEqual(calls[0].args.slice(-4), ["lookup", "--serve", "--project", context.folder]);
    assert.equal((calls[0].options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
    assert.deepEqual(calls[0].child.written.map((r) => [r.op, r.key]), [["key", "a"], ["key", "b"]]);
    // Replies are matched by id, and a line split across chunks is joined.
    const line = JSON.stringify({ id: 2, ok: true, key: "b" }) + "\n";
    calls[0].child.stdout.emit("data", line.slice(0, 5));
    calls[0].child.stdout.emit("data", line.slice(5));
    calls[0].child.answer(1, { key: "a" });
    assert.equal((await first).key, "a");
    assert.equal((await second).key, "b");
  });

  it("passes the data folder setting in the environment", () => {
    const { client, calls } = make();
    void client.lookup({ ...context, dataOverride: "D:\\data" }, "a").catch(() => undefined);
    assert.equal((calls[0].options.env as Record<string, string>).SAROPA_TRANSLATE_SETTINGS_DIR, "D:\\data");
    client.dispose();
  });

  it("fails the waiting requests when the child ends, and starts a new one next time", async () => {
    const { client, calls } = make();
    const first = client.lookup(context, "a");
    calls[0].child.emit("close", 1);
    await assert.rejects(first, /could not be read/);
    void client.lookup(context, "a").catch(() => undefined);
    assert.equal(calls.length, 2);
    client.dispose();
    assert.equal(calls[1].child.killed, true);
  });

  it("stops a child that does not answer in time", async () => {
    const { client, calls, timers } = make();
    const first = client.lookup(context, "a");
    timers.advance(1000);
    await assert.rejects(first);
    assert.equal(calls[0].child.killed, true);
    assert.equal(timers.pending, 0);
  });

  it("keeps at most three children", () => {
    const { client, calls } = make();
    for (const folder of ["a", "b", "c", "d"]) {
      void client.lookup({ ...context, folder }, "k").catch(() => undefined);
    }
    assert.deepEqual(calls.map((c) => c.child.killed), [true, false, false, false]);
    client.dispose();
  });

  it("the screen side checks the request and needs a project", async () => {
    const { client, calls } = make();
    const service = new LookupService(() => context, () => client);
    for (const bad of [null, { op: "other", key: "a" }, { op: "key" }, { op: "key", key: "x".repeat(2001) }]) {
      await assert.rejects(service.request(bad), /cannot be read/);
    }
    assert.equal(calls.length, 0);
    await assert.rejects(new LookupService(() => null, () => client).request({ op: "key", key: "a" }), /Open a project/);
    const reply = service.request({ op: "key", key: "a", id: 99 });
    calls[0].child.answer(1);
    assert.equal((await reply as { ok: boolean }).ok, true);
    service.dispose();
    assert.equal(calls[0].child.killed, true);
  });
});

// Fix: the extension folder was three levels above __dirname, wrong in the single bundle (out/extension.js).
describe("extensionFolder", () => {
  const root = path.resolve("/ext");
  const manifest = (file: string) => file === path.join(root, "package.json");
  it("finds the folder from the tsc layout and from the bundle layout", () => {
    assert.equal(extensionFolder(path.join(root, "out", "src", "services"), manifest), root);
    assert.equal(extensionFolder(path.join(root, "out"), manifest), root);
  });
  it("falls back to the parent when no manifest is above", () => {
    const start = path.resolve("/nowhere/out");
    assert.equal(extensionFolder(start, () => false), path.resolve(start, ".."));
  });
});
