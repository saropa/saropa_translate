/*
 * The child output buffer: it keeps the last characters of a stream and says when the start was dropped.
 */
import { strict as assert } from "assert";
import { describe, it } from "node:test";

import { TailBuffer } from "../../src/tailBuffer";

describe("TailBuffer", () => {
  it("keeps everything under the cap", () => {
    const b = new TailBuffer(10);
    b.push("ab");
    b.push("cd");
    assert.equal(b.text(), "abcd");
    assert.equal(b.overflowed, false);
  });

  it("keeps exactly the tail over the cap", () => {
    const b = new TailBuffer(5);
    ["abc", "def", "g"].forEach((c) => b.push(c));
    assert.equal(b.text(), "cdefg");
    assert.equal(b.overflowed, true);
  });

  it("gives the same tail as slicing the whole text, over many chunks (the list is compacted)", () => {
    const b = new TailBuffer(100);
    let whole = "";
    for (let i = 0; i < 10_000; i += 1) {
      const chunk = `${i};`;
      whole += chunk;
      b.push(chunk);
    }
    assert.equal(b.text(), whole.slice(-100));
  });
});
