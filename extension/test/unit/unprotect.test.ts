/*
 * Remove protection and its Undo (screens/unprotect.ts), with a fake tool: nothing runs, nothing is written.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { handleProtection, protectionLine, UNDO_UNPROTECT_OP, UNPROTECT_OP } from "../../src/screens/unprotect";
import { TabContext } from "../../src/screens/tab";

/** A context whose tool holds `saved` as the protected list; `fail` makes every save refuse. */
function fake(rule: string, saved: string[], fail = false) {
  const list = { saved };
  const review = { ok: true, data: { approval: { protected: true, protectedBy: { rule, value: "D:\\a" } } } };
  const ctx = {
    memory: {},
    t: (text: string, values: Record<string, unknown> = {}) => text.replace(/\{(\w+)\}/g, (_, k) => String(values[k])),
    check: () => review,
    requestCheck: () => undefined,
    refresh: () => undefined,
    run: async ({ args }: { args: string[] }) => {
      if (args[1] === "show") {
        return { ok: true, json: { effective: { B60: { value: list.saved } } }, summary: "" };
      }
      if (fail) {
        return { ok: false, json: null, summary: "The file is held." };
      }
      list.saved = JSON.parse(args[4]);
      return { ok: true, json: null, summary: "" };
    },
  } as unknown as TabContext;
  return { ctx, list };
}

describe("remove protection", () => {
  it("removes only the folder that protects, and Undo adds it back without dropping later additions", async () => {
    const f = fake("folder", ["d:/a/", "D:\\b"]);
    await handleProtection(UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, ["D:\\b"]);
    assert.equal(protectionLine(f.ctx)?.undo, "Undo");
    f.list.saved.push("D:\\c");
    await handleProtection(UNDO_UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, ["D:\\b", "D:\\c", "d:/a/"]);
  });

  it("does nothing for a name protected in code", async () => {
    const f = fake("name", ["D:\\a"]);
    await handleProtection(UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, ["D:\\a"]);
    assert.equal(protectionLine(f.ctx), null);
  });

  it("says why a refused removal failed and what to do", async () => {
    const f = fake("folder", ["D:\\a"], true);
    await handleProtection(UNPROTECT_OP, f.ctx);
    const line = protectionLine(f.ctx)!;
    assert.equal(line.tone, "bad");
    assert.ok(line.text.includes("The file is held.") && line.text.includes("Folder Settings"));
  });
});
