/* Contract C-A: the progress line reader (no child process; chunks are fed by hand). */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LineSplitter, ProgressEvent, ProgressStream, parseProgressLine, percentOf, reasonLine } from "../../src/progressLine";

describe("progress line (contract C-A)", () => {
  it("reads the contract's example line", () => {
    const e = parseProgressLine('saropa-progress: {"v":1,"step":"read_locale","label":"Reading German","done":3,"total":8,"item":"de"}');
    assert.deepEqual(e, { step: "read_locale", label: "Reading German", done: 3, total: 8, item: "de" });
    assert.equal(percentOf(e!), 37);
  });

  it("a missing total is indeterminate: no percent is invented", () => {
    const e = parseProgressLine('saropa-progress: {"v":1,"label":"Counting","done":5}');
    assert.equal(e?.total, undefined);
    assert.equal(percentOf(e!), undefined);
    // A zero total cannot give a percent either.
    assert.equal(parseProgressLine('saropa-progress: {"v":1,"label":"x","done":0,"total":0}')?.total, undefined);
  });

  it("refuses other versions, damaged JSON, missing labels and ordinary lines", () => {
    for (const line of ['saropa-progress: {"v":2,"label":"x"}', "saropa-progress: {not json", 'saropa-progress: {"v":1}',
      "Traceback (most recent call last):", 'saropa-progress: [1]', 'saropa-progress: {"v":1,"label":"  "}']) {
      assert.equal(parseProgressLine(line), null, line);
    }
  });

  it("tolerates CRLF and leading spaces; drops bad numbers", () => {
    const e = parseProgressLine('  saropa-progress: {"v":1,"label":"A","done":-1,"total":"8"}\r');
    assert.deepEqual(e, { step: "", label: "A" });
  });

  it("caps the percent at 100", () => {
    assert.equal(percentOf({ done: 12, total: 8 }), 100);
  });

  it("splits chunks into whole lines, a line across two chunks included", () => {
    const lines: string[] = [];
    const s = new LineSplitter((l) => lines.push(l));
    s.push('saropa-progress: {"v":1,"lab');
    assert.deepEqual(lines, []);
    s.push('el":"A"}\nnext');
    assert.deepEqual(lines, ['saropa-progress: {"v":1,"label":"A"}']);
    s.end();
    assert.deepEqual(lines, ['saropa-progress: {"v":1,"label":"A"}', "next"]);
  });

  it("the stream hands on progress and keeps every other line for the log", () => {
    const seen: ProgressEvent[] = [];
    const st = new ProgressStream((e) => seen.push(e));
    st.push('warning: slow drive\nsaropa-progress: {"v":1,"label":"Reading","done":1,"total":2}\n\nValueError: bad file\n');
    st.end();
    assert.equal(seen.length, 1);
    assert.equal(st.latest?.label, "Reading");
    assert.deepEqual(st.otherLines(), ["warning: slow drive", "ValueError: bad file"]);
  });

  it("a listener that throws does not stop the stream", () => {
    const st = new ProgressStream(() => { throw new Error("display"); });
    st.push('saropa-progress: {"v":1,"label":"A"}\nafter\n');
    assert.deepEqual(st.otherLines(), ["after"]);
  });

  it("the failure reason is the error line, not a traceback frame", () => {
    assert.equal(reasonLine(["Traceback (most recent call last):", '  File "x.py", line 3', "KeyError: 'de'"]), "KeyError: 'de'");
    assert.equal(reasonLine(["ok", '  File "x.py", line 3', "   ^^^^"]), "ok");
    assert.equal(reasonLine([]), "");
  });
});
