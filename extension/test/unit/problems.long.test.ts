/*
 * Audit > Problems, the Long texts card: a row carries the tool's own limit and length for its length.blowup check,
 * and Accept This Text records that one check as fine with the person's note, keeping Undo in the same card.
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and checks are fakes.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { controller } from "../../src/screens/tabs/problems";
import { ProjectCheck } from "../../src/checks/types";
import { fixture, passed, rig } from "./problemsFixtures";

/** The fixture check with one long text (limit 50, length 51) and one ordinary warning that has no numbers. */
function longCheck(): ProjectCheck {
  const check = fixture<ProjectCheck>("project-check.ok.json");
  const base = { kind: "garbage" as const, severity: "broken" as const, resource: "lib/l10n/app_de.arb", locale: "de",
    english: "abcdefghij", value: "x".repeat(51), detail: "length 51 is more than 4 times English 10 plus 10", known: false, where: [] };
  check.problems.push({ ...base, id: "p-long", key: "longKey", checks: ["length.blowup"], blowup: { limit: 50, length: 51 } } as never,
    { ...base, id: "p-plain", key: "plainKey", checks: ["empty"], blowup: null } as never);
  return check;
}

/** Checks with the long text, and the project's approval to change files (*approved* false: not allowed yet). */
function checks(approved = true) {
  return { project: passed("project", longCheck()),
    review: passed("review", { approval: { approved, name: "my_app" }, exportFolder: null } as unknown) };
}

describe("Problems: long texts", () => {
  it("gives a row the tool's limit and length, and no other row any", () => {
    const rows = rig({ checks: checks() }).state().rows;
    assert.deepEqual(rows.find((r) => r.id === "p-long")!.blowup, { limit: 50, length: 51 });
    assert.equal(rows.find((r) => r.id === "p-plain")!.blowup, undefined);
  });

  it("records only the length check as fine, with the note as the reason, and keeps Undo in the card", async () => {
    const r = rig({ checks: checks() });
    await controller.handle("acceptLong", { id: "p-long", note: "  Brand slogan  " }, r.ctx);
    assert.equal(r.runs.length, 1);
    const args = r.runs[0].args;
    assert.equal(args[args.indexOf("--accept-finding") + 1], "length.blowup");
    assert.equal(args[args.indexOf("--reason") + 1], "Brand slogan");
    assert.equal(r.state().undos.length, 1);
    assert.equal(controller.anchor!("acceptLong", { id: "p-long" }, r.ctx), "long");
  });

  it("gives a blank note a default reason, because the tool refuses an acceptance without one", async () => {
    const r = rig({ checks: checks() });
    await controller.handle("acceptLong", { id: "p-long", note: "" }, r.ctx);
    const args = r.runs[0].args;
    assert.match(args[args.indexOf("--reason") + 1], /accepted/i);
  });

  it("refuses a multi-line note in the card with the way out, and runs nothing", async () => {
    const r = rig({ checks: checks() });
    await controller.handle("acceptLong", { id: "p-long", note: "one\ntwo" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.state().notice!.text, /one short line/);
  });

  it("says a row with no numbers is no longer listed, and stops at Allow Changes when changes are not allowed", async () => {
    const r = rig({ checks: checks() });
    await controller.handle("acceptLong", { id: "p-plain", note: "" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.state().notice!.text, /no longer on the list/);
    const blocked = rig({ checks: checks(false) });
    await controller.handle("acceptLong", { id: "p-long", note: "" }, blocked.ctx);
    assert.equal(blocked.runs.length, 0);
    assert.match(blocked.state().notice!.text, /Allow Changes/);
  });
});
