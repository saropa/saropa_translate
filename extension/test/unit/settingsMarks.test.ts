/*
 * The mark on a damaged settings file's failing line (src/settingsMarks.ts), with fake editor diagnostics.
 *
 * Isolation: nothing is read or written; paths are only joined and compared.
 */
import * as assert from "node:assert/strict";
import * as os from "os";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult, ProjectConfig } from "../../src/checks/types";
import { SettingsMarks, failingPlace } from "../../src/settingsMarks";
import { t } from "./helpers";

const FOLDER = path.join(os.tmpdir(), "marked project");
const SETTINGS = path.join(FOLDER, ".saropa/translate", "config.yaml");
const COPY = path.join(os.tmpdir(), "data", "project_configs", "p.json");

/** A finished settings check with this error (null: the file reads). */
function answer(error: Record<string, unknown> | null, ok = true): CheckResult<ProjectConfig> {
  const data = { saved: { exists: true, file: ".saropa/translate/config.yaml", in_hub: false }, error } as unknown as ProjectConfig;
  return { kind: "projconf", at: "2026-12-05T10:00:00Z", ok, data: ok ? data : null, lastGood: null } as CheckResult<ProjectConfig>;
}

/** Marks over a fake editor that records the one mark it holds. */
function marks() {
  const port = { mark: null as null | { file: string; line: number; message: string },
    set(file: string, line: number, message: string) { port.mark = { file, line, message }; },
    clear() { port.mark = null; } };
  return { port, marks: new SettingsMarks(port, t) };
}

const BAD = { reason_key: "projconf.refused.unreadable", reason: "bad file", problems: ["Expecting value"], line: 4, column: 7 };

describe("settings file marks", () => {
  it("marks the failing line of the project's file, saying what to do, and clears it once the file reads", () => {
    const m = marks();
    m.marks.checked(FOLDER, answer(BAD));
    assert.equal(m.port.mark?.file, SETTINGS);
    assert.equal(m.port.mark?.line, 4);
    assert.match(m.port.mark?.message ?? "", /Expecting value \(column 7\)\. Correct it and save/);
    m.marks.checked(FOLDER, answer(null));
    assert.equal(m.port.mark, null);
  });

  it("marks nothing without a line, after a failed check, or for another project", () => {
    const m = marks();
    for (const result of [answer({ reason_key: "x", reason: "schema", problems: ["typo: unknown key"] }), answer(null, false)]) {
      m.marks.checked(FOLDER, answer(BAD));
      m.marks.checked(FOLDER, result);
      assert.equal(m.port.mark, null);
    }
    m.marks.checked(FOLDER, answer(BAD));
    m.marks.reset();
    assert.equal(m.port.mark, null);
    // Not a line number: nothing is marked on a guess.
    for (const line of [0, -1, 1.5, undefined]) {
      assert.equal(failingPlace({ line }), null);
    }
    assert.deepEqual(failingPlace({ line: 2 }), { line: 2, column: 1 });
  });

  it("marks the tool's own copy and asks for a check when it is saved, also after it read again", () => {
    const m = marks();
    assert.equal(m.marks.needsCheck(FOLDER, COPY, true), false);
    m.marks.checked(FOLDER, answer({ ...BAD, copy_path: COPY }));
    assert.equal(m.port.mark?.file, COPY);
    m.marks.checked(FOLDER, answer(null));
    assert.equal(m.marks.needsCheck(FOLDER, COPY, true), true);
    m.marks.reset();
    assert.equal(m.marks.needsCheck(FOLDER, COPY, true), false);
  });

  // Regression: a damaged answer served from the cache was never emitted, so a reload left no mark and a saved copy unchecked.
  it("asks for a new check when the kept answer says the file is damaged", () => {
    const m = marks();
    assert.equal(m.marks.needsRecheck(answer(BAD)), true);
    for (const kept of [null, answer(null), answer(BAD, false)]) {
      assert.equal(m.marks.needsRecheck(kept), false);
    }
  });

  it("leaves a saved project file to the file watch, unless a run has the watch off", () => {
    const m = marks();
    assert.equal(m.marks.needsCheck(FOLDER, SETTINGS, true), false);
    assert.equal(m.marks.needsCheck(FOLDER, SETTINGS, false), true);
    assert.equal(m.marks.needsCheck(FOLDER, path.join(FOLDER, "web", "config.json"), false), false);
    assert.equal(m.marks.needsCheck(null, SETTINGS, false), false);
  });
});

describe("settings mark while the Problems entries are off", () => {
  it("adds no entry: the port is only ever cleared", () => {
    const calls: string[] = [];
    const marks = new SettingsMarks({ set: () => calls.push("set"), clear: () => calls.push("clear") }, ((s: string) => s) as never, () => false);
    marks.checked("D:\\p", { ok: true, data: { saved: { file: "config.yaml" }, error: { line: 3, column: 1, problems: ["x"] } } } as never);
    assert.deepEqual(calls, ["clear"]);
  });
});

