/*
 * Reporting added to the top-level modules (owner: errors trapped and reported everywhere): an unreadable session file,
 * a non-JSON daemon answer, an unreadable setup check, an unexpected bridge failure and a protected-folder probe that
 * failed for a reason other than the rule's own answer. No editor, no real process, no real data folder.
 */
import * as assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { Bridge } from "../../src/bridge";
import { DaemonClient, HttpRequest, readSession } from "../../src/daemonClient";
import { configureErrorReporting, resetErrorReporting } from "../../src/errorReport";
import { isProtectedFolder } from "../../src/logFile";
import { parseItems } from "../../src/setup";
import { HubError, Session } from "../../src/types";

const SESSION: Session = { schema: "daemon-session.v1", url: "http://127.0.0.1:41234", port: 41234, token: "tok-fake" };

/** Recording sinks; every report lands in `entries` (the Output channel text) and `toasts`. */
function sinks() {
  const entries: string[] = [];
  const toasts: string[] = [];
  configureErrorReporting({ t: (m, a) => (a ? m.replace(/\{(\w+)\}/g, (_x, k: string) => String(a[k])) : m),
    channel: (e) => entries.push(e), toast: (_s, text) => { toasts.push(text); return Promise.resolve(undefined); },
    showOutput: () => undefined, openLog: () => undefined });
  return { entries, toasts };
}

describe("top-level reporting", () => {
  beforeEach(() => resetErrorReporting());
  afterEach(() => resetErrorReporting());

  it("a session file that is not JSON is reported with the file named; a missing file is not", () => {
    const s = sinks();
    assert.equal(readSession("x", () => { throw new Error("ENOENT"); }), null);
    assert.equal(s.entries.length, 0);
    assert.equal(readSession("C:\\data\\session.json", () => "{half"), null);
    assert.equal(s.entries.length, 1);
    assert.match(s.entries[0], /daemon session file/);
    assert.match(s.entries[0], /paths: C:\\data\\session\.json/);
  });

  it("a 2xx daemon answer that is not JSON is refused with the head of the body in the log, and raises no notification", async () => {
    const s = sinks();
    const request: HttpRequest = async () => ({ status: 200, body: "<html>proxy page</html>" });
    await assert.rejects(new DaemonClient(() => SESSION, request).load({ view: "overview" }),
      (e: HubError) => e.code === "invalid" && e.message === "bad-answer");
    assert.equal(s.entries.length, 1);
    assert.match(s.entries[0], /proxy page/);
    // The caller shows the HubError in its own card, so the report is log only.
    assert.equal(s.toasts.length, 0);
  });

  it("an empty 2xx body stays an empty answer, and a non-JSON error body keeps the envelope error", async () => {
    sinks();
    const empty: HttpRequest = async () => ({ status: 200, body: "" });
    assert.equal(await new DaemonClient(() => SESSION, empty).load({ view: "overview" }), null);
    const bad: HttpRequest = async () => ({ status: 500, body: "boom" });
    await assert.rejects(new DaemonClient(() => SESSION, bad).load({ view: "overview" }), (e: HubError) => e.status === 500);
  });

  it("setup output that is not the item list is reported with its head; a good list is silent", () => {
    const s = sinks();
    assert.equal(parseItems('[{"item_id":"a","state":"ok"}]')?.length, 1);
    assert.equal(s.entries.length, 0);
    assert.equal(parseItems("No stored PC profile yet."), null);
    assert.equal(parseItems('[{"state":"ok"}]'), null);
    assert.equal(s.entries.length, 2);
    assert.match(s.entries[0], /No stored PC profile yet\./);
    assert.equal(s.toasts.length, 0);
  });

  it("an unexpected bridge failure is reported (log only); a HubError refusal is not", async () => {
    const s = sinks();
    const backend = { live: true, load: async () => { throw new TypeError("bug in the backend"); },
      act: async () => { throw new HubError("refused", "refused"); } };
    const bridge = new Bridge(backend as never);
    const answer = await bridge.handle({ type: "load", id: 1, request: { view: "overview" } });
    assert.equal(answer?.ok, false);
    assert.equal(s.entries.length, 1);
    assert.match(s.entries[0], /bug in the backend/);
    assert.equal(s.toasts.length, 0);
    await bridge.handle({ type: "load", id: 2, request: { view: "no-such-view" } });
    assert.equal(s.entries.length, 1);
  });

  it("a protected-folder probe that fails for another reason than the rule's answer is reported", () => {
    const s = sinks();
    const failing = () => { throw Object.assign(new Error("python not found"), { status: 9, stderr: Buffer.from("no python\n") }); };
    assert.equal(isProtectedFolder("F-other", "T-other", ["py", "-3"], failing), true);
    assert.equal(s.entries.length, 1);
    assert.match(s.entries[0], /protected-folder check/);
    assert.match(s.entries[0], /no python/);
    // The rule's own "protected" exit (3) is an answer, not a failure.
    const protectedAnswer = () => { throw Object.assign(new Error("exit 3"), { status: 3 }); };
    assert.equal(isProtectedFolder("F-prot", "T-other", ["py"], protectedAnswer), true);
    assert.equal(s.entries.length, 1);
  });
});
