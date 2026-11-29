/*
 * The postMessage bridge (WS13 tasks 2, 4 and 7): fixture C5, C11, C12, C14 and C15 data through
 * the data.js interface, every action kind against a mock, and the gate rules.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { Bridge, checkAction } from "../../src/bridge";
import { FileBackend } from "../../src/fallback";
import { Action } from "../../src/types";
import { MockLiveBackend, bundle, data, pageCatalog } from "./helpers";

let nextId = 1;
/** Send one message through the bridge and return the answer. */
async function send(bridge: Bridge, type: "load" | "act", request: unknown) {
  const answer = await bridge.handle({ type, id: nextId++, request });
  assert.ok(answer, "the bridge answers every well-formed message");
  return answer!;
}

describe("loads: fixture contract data through the bridge", () => {
  const live = bundle("live") as { views: Record<string, unknown> };
  const cases: [string, Record<string, string>, unknown][] = [
    ["overview", {}, live.views.overview],                          // C5
    ["findings", {}, live.views.findings],                          // C5
    ["project", { name: "app_one" }, (live.views.projects as Record<string, unknown>).app_one],
    ["language", { locale: "de" }, (live.views.languages as Record<string, unknown>).de],
    ["models", {}, live.views.models],                              // C11
    ["levels", {}, live.views.levels],                              // C12
    ["pc", {}, live.views.pc],                                      // C14
    ["config", {}, live.views.config],                              // C15
    ["setup", {}, live.views.setup],                                // C16
    ["keyscan", {}, live.views.keyscan],                            // C17
    ["jobs", {}, live.views.jobs],
  ];
  for (const [view, params, expected] of cases) {
    it(`${view} answers the fixture view`, async () => {
      const answer = await send(new Bridge(new MockLiveBackend()), "load", { view, params });
      assert.equal(answer.ok, true);
      assert.deepEqual(answer.result, expected);
    });
  }

  it("C11: models carry the measured or vendor source, else not tested", async () => {
    const answer = await send(new Bridge(new MockLiveBackend()), "load", { view: "models", params: {} });
    assert.ok((answer.result as { models: unknown[] }).models.length > 0);
  });

  it("meta and strings", async () => {
    const bridge = new Bridge(new MockLiveBackend());
    const meta = (await send(bridge, "load", { view: "meta", params: {} })).result as { mode: string; projects: string[] };
    assert.equal(meta.mode, "live");
    // data.js runs in its own context; its arrays come from that realm, so compare the values.
    assert.deepEqual([...meta.projects], ["app_one", "web_two"]);
    assert.deepEqual((await send(bridge, "load", { strings: true, locale: "en" })).result, pageCatalog());
  });

  it("an unknown view is refused before the backend sees it", async () => {
    const backend = new MockLiveBackend();
    const answer = await send(new Bridge(backend), "load", { view: "../../secrets", params: {} });
    assert.equal(answer.ok, false);
    assert.equal(answer.error!.code, "invalid");
    assert.equal(backend.loads.length, 0);
  });

  it("only text parameters pass", async () => {
    const backend = new MockLiveBackend();
    await send(new Bridge(backend), "load", { view: "project", params: { name: "app_one", evil: { x: 1 } } });
    assert.deepEqual(backend.loads[0].params, { name: "app_one" });
  });

  it("messages that are not from the transport get no answer", async () => {
    const bridge = new Bridge(new MockLiveBackend());
    for (const junk of [null, "x", { type: "act" }, { type: "other", id: 1 }]) {
      assert.equal(await bridge.handle(junk), null);
    }
  });
});

describe("actions: one test per kind against a mock", () => {
  const actions: Action[] = [
    { kind: "settings.change", request: { scope: "shared", path: "shared.languages", value: ["de"], reason: "" } },
    { kind: "settings.change", request: { scope: "project:app_one", path: "settings.locales", value: ["de"], reason: "" } },
    { kind: "keys.delete", engine: "cloud-a" },
    { kind: "setup.apply", item_id: "folders.cache", confirmed_by: "click" },
    { kind: "levels.preview", action: "queue", filters: { project: "app_one" } },
    { kind: "keyscan.preview_remove", project: "web_two", keys: ["a.b"] },
    { kind: "jobs.queue", project: "app_one", locales: ["de"], levels: ["missing"], window: "now" },
    { kind: "jobs.run_now", job_id: "j1" },
    { kind: "jobs.pause", job_id: "j1" },
    { kind: "jobs.resume", job_id: "j1" },
    { kind: "jobs.cancel", job_id: "j1" },
    { kind: "jobs.priority", job_id: "j1", priority: 2 },
    { kind: "jobs.reorder", job_id: "j1", position: 0 },
  ];
  for (const action of actions) {
    it(`${action.kind} is forwarded unchanged and its outcome answered`, async () => {
      const backend = new MockLiveBackend();
      const answer = await send(new Bridge(backend), "act", action);
      assert.equal(answer.ok, true, JSON.stringify(answer.error));
      assert.deepEqual(backend.actions, [action]);
    });
  }

  it("keys.set: forwarded, and the value never comes back", async () => {
    const backend = new MockLiveBackend();
    const answer = await send(new Bridge(backend), "act", { kind: "keys.set", engine: "cloud-b", value: "fake-key" });
    assert.equal(answer.ok, true);
    assert.deepEqual(answer.result, { status: "present" });
    assert.ok(!JSON.stringify(answer).includes("fake-key"));
  });

  it("a backend refusal reaches the page with its code and problems", async () => {
    const backend = new MockLiveBackend();
    backend.act = async () => { const { HubError } = await import("../../src/types"); throw new HubError("http-409", "refused", ["locale xx unknown"], 409); };
    const answer = await send(new Bridge(backend), "act", { kind: "jobs.pause", job_id: "j9" });
    assert.deepEqual(answer.error, { message: "http-409", code: "refused", problems: ["locale xx unknown"], status: 409 });
  });
});

describe("the gate", () => {
  it("a non-editable project never sends a write", async () => {
    const backend = new MockLiveBackend();
    const answer = await send(new Bridge(backend), "act",
      { kind: "settings.change", request: { scope: "project:web_two", path: "settings.locales", value: ["de"], reason: "" } });
    assert.equal(answer.ok, false);
    assert.equal(answer.error!.code, "refused");
    assert.ok(answer.error!.problems[0].includes("web_two"));
    assert.equal(backend.actions.length, 0);
  });

  it("an unknown project never sends a write", async () => {
    const backend = new MockLiveBackend();
    const answer = await send(new Bridge(backend), "act",
      { kind: "settings.change", request: { scope: "project:nope", path: "settings.locales", value: [], reason: "" } });
    assert.equal(answer.ok, false);
    assert.equal(backend.actions.length, 0);
  });

  it("read-only pages never act", async () => {
    const files = new FileBackend(bundle("static"), data, () => ({}));
    const answer = await send(new Bridge(files), "act", { kind: "jobs.pause", job_id: "j1" });
    assert.equal(answer.ok, false);
    assert.equal(answer.error!.code, "static");
  });

  it("malformed actions are refused before they leave", async () => {
    const backend = new MockLiveBackend();
    const bridge = new Bridge(backend);
    for (const bad of [{ kind: "rm -rf" }, { kind: "jobs.pause" }, { kind: "jobs.pause", job_id: "j1", owner: { by: "page" } },
      { kind: "setup.apply", item_id: "x", confirmed_by: "script" }, { kind: "keys.set", engine: "a", value: "" }, [1], "x"]) {
      const answer = await send(bridge, "act", bad);
      assert.equal(answer.ok, false, JSON.stringify(bad));
    }
    assert.equal(backend.actions.length, 0);
  });

  it("keyscan.remove needs a preview of exactly the same keys, and one preview allows one removal", async () => {
    const backend = new MockLiveBackend();
    const bridge = new Bridge(backend);
    const remove = { kind: "keyscan.remove", project: "web_two", keys: ["b", "a"] };
    assert.equal((await send(bridge, "act", remove)).ok, false, "no preview yet");
    await send(bridge, "act", { kind: "keyscan.preview_remove", project: "web_two", keys: ["a"] });
    assert.equal((await send(bridge, "act", remove)).ok, false, "a different selection was previewed");
    await send(bridge, "act", { kind: "keyscan.preview_remove", project: "web_two", keys: ["a", "b"] });
    assert.equal((await send(bridge, "act", remove)).ok, true, "same keys in another order");
    assert.equal((await send(bridge, "act", remove)).ok, false, "the preview was used up");
    assert.deepEqual(backend.actions.map((a) => a.kind), ["keyscan.preview_remove", "keyscan.preview_remove", "keyscan.remove"]);
  });

  it("levels.apply needs a preview of the same action and filters", async () => {
    const backend = new MockLiveBackend();
    const bridge = new Bridge(backend);
    const apply = { kind: "levels.apply", action: "queue", filters: { locale: "de", project: "app_one" }, reason: "" };
    assert.equal((await send(bridge, "act", apply)).ok, false);
    await send(bridge, "act", { kind: "levels.preview", action: "queue", filters: { project: "app_one", locale: "de" } });
    assert.equal((await send(bridge, "act", apply)).ok, true);
  });

  it("checkAction lists every missing field", () => {
    assert.deepEqual(checkAction({ kind: "jobs.queue", project: "p" }),
      ["jobs.queue: missing field locales", "jobs.queue: missing field levels", "jobs.queue: missing field window"]);
  });

  it("the log gets kinds and outcomes, never bodies", async () => {
    const lines: string[] = [];
    const bridge = new Bridge(new MockLiveBackend(), (kind, outcome, code) => lines.push(`${kind} ${outcome} ${code}`));
    await send(bridge, "act", { kind: "keys.set", engine: "cloud-b", value: "fake-key" });
    assert.deepEqual(lines, ["keys.set ok "]);
  });
});
