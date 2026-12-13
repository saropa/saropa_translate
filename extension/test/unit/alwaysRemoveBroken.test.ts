/*
 * The setting "Always remove broken translations" after a project check (C12 points 1-2): when it runs, what it runs,
 * and that a project that does not allow changes, or a check with no broken text, is never followed.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CheckResult, ProjectCheck } from "../../src/checks/types";
import { AlwaysRemoveBroken, parseRemoveBroken, removeBrokenRequest, removedNothing } from "../../src/services/alwaysRemoveBroken";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { t } from "./helpers";

function check(opts: { broken?: number; ready?: boolean; at?: string; registered?: boolean } = {}): CheckResult {
  const data = {
    schema: "project-check.v1", generated_at: opts.at ?? "2026-12-13T10:00:00Z", state: "ok",
    project: { name: "my_app", folder: "/p", kind: "flutter", registered: opts.registered ?? true },
    totals: { languages: 1, texts: 3, broken: opts.broken ?? 2, warnings: 0, missing: 0, unused: 0, unused_pending: false },
    removals: { texts: 0, removals: 0, repeats: 0, by_setting: 0, rows: [], truncated: false, always_remove: true,
      auto_ready: opts.ready ?? true, error: null },
  } as unknown as ProjectCheck;
  return { kind: "project", ok: true, at: "2026-12-13T10:00:01Z", data } as CheckResult;
}

function rig(answer: unknown = { enabled: true, applied: true, found: 2, removed: 2, refused: [] }) {
  const runs: RunRequest[] = [];
  const told: [number, string][] = [];
  let acting = false;
  const service = new AlwaysRemoveBroken({
    t, log: () => undefined, acting: () => acting,
    start: async (request) => { runs.push(request); return { ok: true, code: 0, reason: "done", json: answer } as unknown as RunOutcome; },
    removed: (count, project) => told.push([count, project]),
  });
  return { service, runs, told, setActing: (v: boolean) => { acting = v; } };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

describe("always remove broken translations", () => {
  it("runs levels remove-broken once per check that found broken text, and says what it removed", async () => {
    const r = rig();
    r.service.checkDone(check());
    r.service.checkDone(check());
    await settle();
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args, ["levels", "remove-broken", "my_app", "--apply", "--json"]);
    assert.equal(r.runs[0].click, false);
    assert.equal(r.runs[0].writesProject, true);
    assert.deepEqual(r.told, [[2, "my_app"]]);
  });

  it("never runs with the setting off or changes not allowed, without broken text, or unregistered", async () => {
    const r = rig();
    r.service.checkDone(check({ ready: false }));
    r.service.checkDone(check({ broken: 0, at: "b" }));
    r.service.checkDone(check({ registered: false, at: "c" }));
    await settle();
    assert.equal(r.runs.length, 0);
  });

  it("waits while a click is writing, then follows the next check", async () => {
    const r = rig();
    r.setActing(true);
    r.service.checkDone(check({ at: "a" }));
    r.setActing(false);
    r.service.checkDone(check({ at: "a" }));
    await settle();
    assert.equal(r.runs.length, 1);
  });

  it("a pass that removed nothing and refused nothing is quiet", () => {
    assert.equal(removedNothing({ enabled: true, removed: 0, refused: [] }), true);
    assert.equal(removedNothing({ enabled: true, removed: 0, refused: [{}] }), false);
    assert.equal(parseRemoveBroken({ nope: 1 }), null);
    assert.equal(removeBrokenRequest(t, "x").quietWhen, removedNothing);
  });
});
