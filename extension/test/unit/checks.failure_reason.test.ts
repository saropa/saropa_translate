/*
 * The failure line of the failed-translations and handover kinds (bugs/check_problems_tab_timeout.md section 2): a
 * timeout, a start failure, a Stop, a hub crash envelope and a non-answer each get their own plain line, and none of
 * them repeats the card's "could not be made" frame around a second copy of that sentence.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { failureLine } from "../../src/checks/failureReason";
import { parseFailed } from "../../src/checks/kinds/failed";
import { parsePlan } from "../../src/checks/kinds/handover";
import { CheckFailed, CliResult } from "../../src/checks/types";

/** A command result with the given end; the answer is empty unless a test adds one. */
function out(over: Partial<CliResult> = {}): CliResult {
  return { code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...over };
}

const SUBJECT = "The failed translations report";

describe("failureLine", () => {
  it("a timeout says it took too long, what to do and where to look", () => {
    const line = failureLine(out({ code: null, reason: "timeout" }), SUBJECT);
    assert.match(line, /took too long and was stopped/);
    assert.match(line, /Try Again/);
    assert.match(line, /log/);
  });

  it("a timeout named only by the tool's cause reads the same", () => {
    assert.match(failureLine(out({ cause: { code: "timeout", facts: {} } }), SUBJECT), /took too long/);
  });

  it("a start failure points at the Python path in Setup", () => {
    assert.match(failureLine(out({ code: null, reason: "spawn" }), SUBJECT), /Python path in Setup/);
  });

  it("a Stop says the check was stopped, not that it failed", () => {
    assert.match(failureLine(out({ code: null, reason: "cancel" }), SUBJECT), /was stopped/);
  });

  it("a hub crash envelope's own what, why and what to do are the reason", () => {
    const json = { ok: false, v: 1, cause: { code: "file_locked", what: "A file is locked.", why: "Another program holds it.", todo: "Close it and try again." },
      detail: "PermissionError", log: "D:\\logs\\errors.log", exit_code: 70 };
    const line = failureLine(out({ code: 70, json }), SUBJECT);
    assert.equal(line, "A file is locked. Another program holds it. Close it and try again.");
  });

  it("a cause with a detail line quotes it once, without doubling its period", () => {
    const line = failureLine(out({ code: 1, cause: { code: "unknown", facts: { detail: "Disk is full." } } }), SUBJECT);
    assert.match(line, /the tool said: "Disk is full"\. Press Try Again/);
  });

  it("an exit with no usable document says there was no usable answer", () => {
    assert.match(failureLine(out({ code: 0, json: { schema: "other" } }), SUBJECT), /no usable answer/);
  });

  it("never repeats the subject or the words 'could not be made' twice", () => {
    for (const r of [out({ reason: "timeout", code: null }), out({ reason: "spawn", code: null }), out()]) {
      const line = failureLine(r, SUBJECT);
      assert.equal(line.split("could not be made").length - 1 <= 1, true, line);
      assert.equal(line.split(SUBJECT).length - 1 <= 1, true, line);
    }
  });
});

describe("parseFailed and parsePlan keep the old fixed line without a command result, and name the cause with one", () => {
  it("failed: a timeout result gives the timeout line", () => {
    assert.throws(() => parseFailed(null, "", out({ code: null, reason: "timeout" })),
      (e: unknown) => e instanceof CheckFailed && /failed translations report could not be made because the check took too long/.test(e.message));
  });

  it("failed: without a result the plain line stays", () => {
    assert.throws(() => parseFailed(null, ""), (e: unknown) => e instanceof CheckFailed && e.message === "The failed translations report could not be made.");
  });

  it("handover: a crash envelope's words reach the failure line", () => {
    const json = { ok: false, cause: { code: "unknown", what: "The tool stopped.", why: "It hit an error.", todo: "Open the log." }, exit_code: 70 };
    assert.throws(() => parsePlan(json, "", out({ code: 70, json })),
      (e: unknown) => e instanceof CheckFailed && e.message === "The tool stopped. It hit an error. Open the log.");
  });

  it("handover: no answer names it", () => {
    assert.throws(() => parsePlan(null, "", out()),
      (e: unknown) => e instanceof CheckFailed && /list of texts for an AI tool could not be made because the tool gave no usable answer/.test(e.message));
  });

  it("handover: without a result the plain line stays", () => {
    assert.throws(() => parsePlan(null, ""), (e: unknown) => e instanceof CheckFailed && e.message === "The list of texts for an AI tool could not be made.");
  });
});
