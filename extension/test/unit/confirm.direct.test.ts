/*
 * ConfirmStore.directId: the host redeems a direct question (ConfirmRequest.direct) right after the op that asked
 * it, so the button's own click is the go-ahead. A plain question must never be reported as direct.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ConfirmStore } from "../../src/screens/confirm";

describe("ConfirmStore direct questions", () => {
  it("reports the id of a direct question only, and not after it is taken", () => {
    let n = 0;
    const store = new ConfirmStore(() => `id${++n}`);
    // A plain question is never redeemed by the host on its own.
    store.issue("benchmark", { text: "Replace?", action: "Replace" });
    assert.equal(store.directId("benchmark"), null);
    // A direct one is, and only once: taking it closes it.
    const id = store.issue("benchmark", { text: "Download?", action: "Download", direct: true });
    assert.equal(store.directId("benchmark"), id);
    assert.ok(store.take("benchmark", id));
    assert.equal(store.directId("benchmark"), null);
  });
});
