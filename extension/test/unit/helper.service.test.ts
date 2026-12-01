/*
 * The background helper's starter (src/services/helper.ts) over a fake spawn: no process is started.
 *
 * Pinned: the one command it builds, that the owner go-ahead never reaches the helper, that a second
 * click starts no second copy, that Stop only ends what this window started, and the plain failure codes.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { OWNER_GO_ENV } from "../../src/pageGate";
import { HelperService } from "../../src/services/helper";
import { FakeChild, FakeSpawn, flush } from "./fakeChild";

/** A starter over a fake spawn, with the kill recorded instead of done. */
function rig(repo: string | null = path.resolve("T")) {
  const spawn = new FakeSpawn();
  const killed: unknown[] = [];
  const service = new HelperService({
    repo: () => repo, python: () => ["py", "-3"], spawn: spawn.spawn,
    // The go-ahead is set in the inherited environment on purpose: the starter has to remove it.
    env: () => ({ [OWNER_GO_ENV]: "leaked", PATH: "p" }), kill: (child) => { killed.push(child); },
  });
  return { service, spawn, killed };
}

describe("HelperService", () => {
  it("starts daemon serve --no-browser once, with no owner go-ahead in its environment", async () => {
    const r = rig();
    const started = r.service.start();
    // "spawn" is what a real child emits once the process exists.
    r.spawn.last.child.emit("spawn");
    assert.deepEqual(await started, { ok: true, why: "" });
    assert.equal(r.spawn.last.file, "py");
    assert.deepEqual(r.spawn.last.args.slice(-3), ["daemon", "serve", "--no-browser"]);
    const env = r.spawn.last.options.env as Record<string, string>;
    assert.equal(env[OWNER_GO_ENV], undefined);
    assert.equal(env.PATH, "p");
    assert.equal(r.service.owned(), true);
  });

  it("a second Start while it is up starts nothing", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    assert.deepEqual(await r.service.start(), { ok: true, why: "" });
    assert.equal(r.spawn.calls.length, 1);
  });

  it("a second Start before the first one's process exists shares it instead of starting another", async () => {
    const r = rig();
    const first = r.service.start();
    const second = r.service.start();
    r.spawn.last.child.emit("spawn");
    assert.deepEqual(await first, { ok: true, why: "" });
    assert.deepEqual(await second, { ok: true, why: "" });
    assert.equal(r.spawn.calls.length, 1);
  });

  it("Stop ends the child it started, and a second Stop says it has no helper of its own", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    assert.deepEqual(await r.service.stop(), { ok: true, why: "" });
    assert.equal(r.killed.length, 1);
    assert.equal(r.service.owned(), false);
    assert.deepEqual(await r.service.stop(), { ok: false, why: "elsewhere" });
    assert.equal(r.killed.length, 1);
  });

  it("a helper that ends by itself frees the slot, so the next Start launches it again", async () => {
    const r = rig();
    const first = r.service.start();
    r.spawn.last.child.emit("spawn");
    await first;
    r.spawn.last.child.emit("exit", 1);
    await flush(3);
    assert.equal(r.service.owned(), false);
    const again = r.service.start();
    r.spawn.last.child.emit("spawn");
    await again;
    assert.equal(r.spawn.calls.length, 2);
  });

  it("no tool folder and a missing Python answer with a code, and start nothing", async () => {
    const none = rig(null);
    assert.deepEqual(await none.service.start(), { ok: false, why: "no_tool" });
    assert.equal(none.spawn.calls.length, 0);
    const r = rig();
    const started = r.service.start();
    (r.spawn.last.child as FakeChild).emit("error", new Error("ENOENT"));
    assert.deepEqual(await started, { ok: false, why: "not_started" });
    assert.equal(r.service.owned(), false);
  });
});
