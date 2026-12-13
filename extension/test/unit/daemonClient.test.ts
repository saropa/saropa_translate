/* The daemon client against a fake HTTP layer (WS13 tasks 1, 2, 4; D27 loopback and token rules). */
import * as assert from "node:assert/strict";
import * as http from "http";
import { AddressInfo } from "net";
import { describe, it } from "node:test";

import { DaemonClient, HttpCall, HttpRequest, QUEUE_IDLE_TIMEOUT_MS, checkSession, readSession } from "../../src/daemonClient";
import { HubError, Session } from "../../src/types";

const SESSION: Session = { schema: "daemon-session.v1", url: "http://127.0.0.1:41234", port: 41234, token: "tok-fake" };
const STATUS = { schema: "jobs.v1", generated_at: "x", daemon: { state: "idle" }, jobs: [], alerts: [] };

/** A fake HTTP layer that records calls and answers from a function. */
function fake(answer: (c: HttpCall) => { status: number; body: unknown }): { calls: HttpCall[]; request: HttpRequest } {
  const calls: HttpCall[] = [];
  return { calls, request: async (c) => { calls.push(c); const a = answer(c); return { status: a.status, body: JSON.stringify(a.body) }; } };
}

describe("session file", () => {
  it("accepts a loopback daemon-session.v1 with a token", () => {
    assert.deepEqual(checkSession(SESSION), SESSION);
  });

  it("refuses any other host, a port mismatch, no token or another schema", () => {
    for (const bad of [{ ...SESSION, url: "http://192.168.1.5:41234" }, { ...SESSION, url: "http://localhost:41234" },
      { ...SESSION, url: "https://127.0.0.1:41234" }, { ...SESSION, port: 1 }, { ...SESSION, token: "" },
      { ...SESSION, schema: "other" }, null, "text"]) {
      assert.equal(checkSession(bad), null, JSON.stringify(bad));
    }
  });

  it("a missing or broken file is no session", () => {
    assert.equal(readSession("x", () => { throw new Error("ENOENT"); }), null);
    assert.equal(readSession("x", () => "{half"), null);
    assert.deepEqual(readSession("x", () => JSON.stringify(SESSION)), SESSION);
  });
});

// Regression ("body is not JSON"): the fake HTTP layer below never showed how Node frames a body, so this one
// goes through the real transport to a throwaway loopback server.
describe("the real transport", () => {
  it("sends an action with its length in bytes, never chunked, as the helper's server reads it", async () => {
    const seen: { headers: http.IncomingHttpHeaders; body: string }[] = [];
    const server = http.createServer((req, res) => {
      const chunks: Buffer[] = [];
      req.on("data", (c: Buffer) => chunks.push(c));
      req.on("end", () => {
        seen.push({ headers: req.headers, body: Buffer.concat(chunks).toString("utf8") });
        res.end("{}");
      });
    });
    await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
    const port = (server.address() as AddressInfo).port;
    try {
      // Non-ASCII text: its byte length differs from its character count.
      const action = { kind: "jobs.pause", job_id: "caf\u00e9" };
      await new DaemonClient(() => ({ ...SESSION, url: `http://127.0.0.1:${port}`, port })).act(action);
      assert.equal(seen[0].headers["transfer-encoding"], undefined);
      assert.equal(Number(seen[0].headers["content-length"]), Buffer.byteLength(JSON.stringify(action)));
      assert.deepEqual(JSON.parse(seen[0].body), action);
    } finally {
      server.close();
    }
  });
});

describe("requests", () => {
  it("sends the token in the header, never in the URL, with the loopback Host", async () => {
    const f = fake(() => ({ status: 200, body: STATUS }));
    await new DaemonClient(() => SESSION, f.request).status();
    assert.equal(f.calls[0].url, "http://127.0.0.1:41234/api/status");
    assert.equal(f.calls[0].headers["X-Saropa-Session"], "tok-fake");
    assert.equal(f.calls[0].headers.Host, "127.0.0.1:41234");
    assert.ok(!f.calls[0].url.includes("tok-fake"));
  });

  it("only the idle check gets the long limit", async () => {
    const f = fake(() => ({ status: 200, body: {} }));
    const c = new DaemonClient(() => SESSION, f.request);
    await c.act({ kind: "jobs.queue_idle" });
    await c.act({ kind: "jobs.pause", job_id: "j" });
    assert.deepEqual(f.calls.map((x) => x.timeoutMs), [QUEUE_IDLE_TIMEOUT_MS, undefined]);
  });

  it("views, strings and actions use the WS11 routes", async () => {
    const f = fake(() => ({ status: 200, body: { ok: 1 } }));
    const c = new DaemonClient(() => SESSION, f.request);
    await c.load({ view: "project", params: { name: "app one" } });
    await c.load({ strings: true, locale: "pt-BR" });
    await c.act({ kind: "jobs.pause", job_id: "j1" });
    assert.deepEqual(f.calls.map((x) => `${x.method} ${x.url.slice(SESSION.url.length)}`),
      ["GET /api/view/project?name=app+one", "GET /api/strings?locale=pt-BR", "POST /api/action"]);
    assert.equal(f.calls[2].headers["Content-Type"], "application/json");
    assert.deepEqual(JSON.parse(f.calls[2].body!), { kind: "jobs.pause", job_id: "j1" });
  });

  it("a refused action keeps the envelope's code and problems", async () => {
    const f = fake(() => ({ status: 409, body: { ok: false, kind: "settings.change", error: { code: "refused", problems: ["no", 3] } } }));
    await assert.rejects(new DaemonClient(() => SESSION, f.request).act({ kind: "settings.change", request: {} }),
      (e: HubError) => e.code === "refused" && e.status === 409 && e.problems.length === 1 && e.problems[0] === "no"
        // The failure names its request, so a screen can.
        && e.request === `POST ${SESSION.url}/api/action (settings.change)`);
  });

  it("no session or a refused connection is offline", async () => {
    await assert.rejects(new DaemonClient(() => null, fake(() => ({ status: 200, body: {} })).request).status(),
      (e: HubError) => e.code === "offline");
    const down: HttpRequest = async () => { throw new Error("ECONNREFUSED"); };
    await assert.rejects(new DaemonClient(() => SESSION, down).status(), (e: HubError) => e.code === "offline");
  });

  it("a status answer that is not jobs.v1 or jobs.v2 is refused", async () => {
    const f = fake(() => ({ status: 200, body: { schema: "other" } }));
    await assert.rejects(new DaemonClient(() => SESSION, f.request).status(), (e: HubError) => e.code === "invalid");
  });

  it("a jobs.v2 answer (Activity plan 5.2) reads as well as an older helper's jobs.v1", async () => {
    const f = fake(() => ({ status: 200, body: { ...STATUS, schema: "jobs.v2" } }));
    assert.equal((await new DaemonClient(() => SESSION, f.request).status()).schema, "jobs.v2");
  });

  it("the browser link must point back at the same loopback server", async () => {
    const good = fake(() => ({ status: 200, body: { url: SESSION.url + "/open?code=abc" } }));
    assert.equal(await new DaemonClient(() => SESSION, good.request).openUrl(), SESSION.url + "/open?code=abc");
    const bad = fake(() => ({ status: 200, body: { url: "http://evil.example/open?code=abc" } }));
    await assert.rejects(new DaemonClient(() => SESSION, bad.request).openUrl());
  });
});
